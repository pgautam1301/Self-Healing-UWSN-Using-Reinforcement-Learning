#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/mobility-module.h"
#include "ns3/aqua-sim-ng-module.h"
#include "ns3/applications-module.h"

#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <cctype>
#include <cmath>
#include <algorithm>
#include <set>

using namespace ns3;

static uint32_t g_sourceTxCount = 0;
static uint32_t g_sinkRxCount = 0;
static uint32_t g_preFailRxCount = 0;
static uint32_t g_postFail1RxCount = 0;
static uint32_t g_postFail2RxCount = 0;
static double g_fail1Time = 20.0;
static double g_fail2Time = 1e9;

struct NodeSpec
{
    uint16_t addr;
    Vector pos;
    double residualEnergy;
    std::string role;
    double txRange;
    double failureTime;

    NodeSpec() : addr(0), pos(0, 0, 0), residualEnergy(100.0), role(""), txRange(250.0), failureTime(-1.0) {}
    NodeSpec(uint16_t a, Vector p, double e, std::string r, double tr = 250.0, double ft = -1.0)
        : addr(a), pos(p), residualEnergy(e), role(r), txRange(tr), failureTime(ft) {}
};

static bool FindJsonKey(const std::string &obj, const std::string &key, size_t &valStart)
{
    std::string pattern = "\"" + key + "\"";
    size_t kpos = obj.find(pattern);
    if (kpos == std::string::npos) return false;
    size_t colonPos = obj.find(':', kpos + pattern.length());
    if (colonPos == std::string::npos) return false;
    valStart = colonPos + 1;
    while (valStart < obj.length() && (std::isspace(obj[valStart]) || obj[valStart] == '\r' || obj[valStart] == '\n')) valStart++;
    return (valStart < obj.length());
}

static bool GetJsonString(const std::string &obj, const std::string &key, std::string &outVal)
{
    size_t vstart = 0;
    if (!FindJsonKey(obj, key, vstart)) return false;
    if (obj[vstart] != '"') return false;
    size_t vend = obj.find('"', vstart + 1);
    if (vend == std::string::npos) return false;
    outVal = obj.substr(vstart + 1, vend - vstart - 1);
    return true;
}

static bool GetJsonDouble(const std::string &obj, const std::string &key, double &outVal)
{
    size_t vstart = 0;
    if (!FindJsonKey(obj, key, vstart)) return false;
    size_t vend = vstart;
    while (vend < obj.length() && (std::isdigit(obj[vend]) || obj[vend] == '.' || obj[vend] == '-' || obj[vend] == '+'))
    {
        vend++;
    }
    if (vend == vstart) return false;
    try {
        outVal = std::stod(obj.substr(vstart, vend - vstart));
        return true;
    } catch (...) {
        return false;
    }
}

static bool GetJsonInt(const std::string &obj, const std::string &key, int &outVal)
{
    double d = 0;
    if (!GetJsonDouble(obj, key, d)) return false;
    outVal = static_cast<int>(d);
    return true;
}

static bool GetJsonBool(const std::string &obj, const std::string &key, bool &outVal)
{
    size_t vstart = 0;
    if (!FindJsonKey(obj, key, vstart)) return false;
    if (obj.compare(vstart, 4, "true") == 0) { outVal = true; return true; }
    if (obj.compare(vstart, 5, "false") == 0) { outVal = false; return true; }
    return false;
}

static bool LoadCustomTopologyJson(
    const std::string &path,
    std::vector<NodeSpec> &specs,
    Vector &targetPos,
    std::vector<std::pair<uint16_t, double>> &customFailures,
    double defaultRange,
    std::string &errorMsg)
{
    std::ifstream in(path.c_str());
    if (!in.is_open())
    {
        errorMsg = "Cannot open file: " + path;
        return false;
    }
    std::stringstream buffer;
    buffer << in.rdbuf();
    std::string jsonStr = buffer.str();
    in.close();

    if (jsonStr.find('{') == std::string::npos || jsonStr.rfind('}') == std::string::npos)
    {
        errorMsg = "Invalid or empty JSON structure in file: " + path;
        return false;
    }

    size_t npos = jsonStr.find("\"nodes\"");
    if (npos == std::string::npos)
    {
        errorMsg = "Missing 'nodes' array in JSON topology";
        return false;
    }
    size_t openBracket = jsonStr.find('[', npos);
    if (openBracket == std::string::npos)
    {
        errorMsg = "Malformed 'nodes' array in JSON topology";
        return false;
    }

    // Extract individual node JSON objects
    size_t pos = openBracket + 1;
    int depth = 0;
    size_t objStart = std::string::npos;
    std::vector<std::string> nodeBlocks;

    while (pos < jsonStr.length())
    {
        char c = jsonStr[pos];
        if (c == '[') depth++;
        else if (c == ']') {
            if (depth == 0) break;
            depth--;
        }
        else if (c == '{') {
            if (objStart == std::string::npos) objStart = pos;
        }
        else if (c == '}') {
            if (objStart != std::string::npos) {
                nodeBlocks.push_back(jsonStr.substr(objStart, pos - objStart + 1));
                objStart = std::string::npos;
            }
        }
        pos++;
    }

    if (nodeBlocks.size() < 2)
    {
        errorMsg = "Topology must contain at least 2 nodes (found " + std::to_string(nodeBlocks.size()) + ")";
        return false;
    }

    int sourceIdRoot = -1;
    int sinkIdRoot = -1;
    GetJsonInt(jsonStr, "source_id", sourceIdRoot);
    GetJsonInt(jsonStr, "sink_id", sinkIdRoot);

    std::set<uint16_t> seenIds;
    std::vector<NodeSpec> sources;
    std::vector<NodeSpec> sinks;
    std::vector<NodeSpec> relays;

    for (const auto &block : nodeBlocks)
    {
        int id = -1;
        if (!GetJsonInt(block, "id", id) || id < 0)
        {
            errorMsg = "Node object missing or has invalid 'id'";
            return false;
        }
        uint16_t addr = static_cast<uint16_t>(id);
        if (seenIds.count(addr))
        {
            errorMsg = "Duplicate node ID: " + std::to_string(id);
            return false;
        }
        seenIds.insert(addr);

        double x = 0.0, y = 0.0, z = 0.0;
        if (!GetJsonDouble(block, "x", x) || !GetJsonDouble(block, "y", y) || !GetJsonDouble(block, "z", z))
        {
            errorMsg = "Node " + std::to_string(id) + " missing valid x, y, or z coordinates";
            return false;
        }

        double energy = 100.0;
        GetJsonDouble(block, "initial_energy", energy);
        if (energy <= 0.0) energy = 100.0;

        double txRange = defaultRange;
        GetJsonDouble(block, "tx_range", txRange);
        if (txRange <= 0.0) txRange = defaultRange;

        std::string role = "sensor";
        GetJsonString(block, "role", role);

        bool isSrc = false;
        GetJsonBool(block, "is_source", isSrc);
        if (role == "source" || id == sourceIdRoot) isSrc = true;

        bool isSnk = false;
        GetJsonBool(block, "is_sink", isSnk);
        if (role == "sink" || id == sinkIdRoot) isSnk = true;

        double failTime = -1.0;
        GetJsonDouble(block, "failure_time", failTime);

        if (failTime > 0.0)
        {
            customFailures.push_back({addr, failTime});
        }

        NodeSpec spec(addr, Vector(x, y, z), energy, role, txRange, failTime);

        if (isSrc)
        {
            sources.push_back(spec);
        }
        else if (isSnk)
        {
            sinks.push_back(spec);
        }
        else
        {
            relays.push_back(spec);
        }
    }

    if (sources.size() != 1)
    {
        errorMsg = "Topology must contain exactly 1 Source node (found " + std::to_string(sources.size()) + ")";
        return false;
    }
    if (sinks.size() != 1)
    {
        errorMsg = "Topology must contain exactly 1 Sink node (found " + std::to_string(sinks.size()) + ")";
        return false;
    }
    if (sources[0].addr == sinks[0].addr)
    {
        errorMsg = "Source and Sink cannot share the same node ID: " + std::to_string(sources[0].addr);
        return false;
    }

    // Sort intermediate relays by ID
    std::sort(relays.begin(), relays.end(), [](const NodeSpec &a, const NodeSpec &b) {
        return a.addr < b.addr;
    });

    // Construct ordered specs: Source at 0, Relays 1..N-2, Sink at N-1
    specs.clear();
    specs.push_back(sources[0]);
    for (const auto &r : relays)
    {
        specs.push_back(r);
    }
    specs.push_back(sinks[0]);

    // Target position is Sink position
    targetPos = sinks[0].pos;

    // Sort custom failures by failure time
    std::sort(customFailures.begin(), customFailures.end(), [](const std::pair<uint16_t, double> &a, const std::pair<uint16_t, double> &b) {
        return a.second < b.second;
    });

    return true;
}

static void
FailNode(Ptr<AquaSimNetDevice> device, uint16_t addrId)
{
    std::cout << "\n*** [FAULT-INJECT] Time=" << Simulator::Now().GetSeconds()
              << "s Failing NodeAddr=" << addrId << " ***\n" << std::endl;
    device->SetAttribute("SetFailureStatus", BooleanValue(true));
}

static void
SourceTxTrace(Ptr<const Packet> packet)
{
    g_sourceTxCount++;
    std::cout << "[SOURCE-TX] PacketUID=" << packet->GetUid()
              << " Size=" << packet->GetSize()
              << " Time=" << Simulator::Now().GetSeconds() << "s"
              << std::endl;
}

static void
SinkRoutingRxTrace(Ptr<const Packet> packet)
{
    double now = Simulator::Now().GetSeconds();
    g_sinkRxCount++;
    if (now < g_fail1Time)
    {
        g_preFailRxCount++;
    }
    else if (now < g_fail2Time)
    {
        g_postFail1RxCount++;
    }
    else
    {
        g_postFail2RxCount++;
    }
    std::cout << "[SINK-RX] PacketUID=" << packet->GetUid()
              << " Bytes=" << packet->GetSize()
              << " Time=" << now << "s"
              << std::endl;
}

static void
SinkRxCallback(Ptr<Socket> socket)
{
    Ptr<Packet> packet;
    while ((packet = socket->Recv()))
    {
        std::cout << "[SINK-SOCKET-RX] PacketUID=" << packet->GetUid()
                  << " Bytes=" << packet->GetSize()
                  << " Time=" << Simulator::Now().GetSeconds() << "s"
                  << std::endl;
    }
}

int
main(int argc, char *argv[])
{
    std::string scenario = "multi-cand";
    uint32_t runNumber = 1;
    double simStop = 75.0;
    double range = 250.0;
    uint32_t dataRate = 160; // 40B * 8 / 160bps = 2.0s interval
    uint32_t packetSize = 40;
    bool selfHealing = true;
    bool continuousLearning = true;
    std::string trafficLoad = "normal";      // normal (2.0s) or high (0.5s)
    uint32_t packetCount = 0;                // 0 = legacy time-bounded behavior up to simStop
    double packetInterval = 0.0;             // 0.0 = legacy trafficLoad mapping
    std::string failurePattern = "single";   // none, single, multiple
    bool lowEnergyRelay = false;             // if true, key relay starts with 15J
    double rlWeight = 0.4;                   // share of learned Q in next-hop score
    bool use16States = true;                 // Use 16-state multi-tier energy model
    std::string loadQTablePath = "";
    std::string saveQTablePath = "";
    std::string customTopologyPath = "";
    std::string routing = "vbf";             // vbf (our RL protocol) | dbr | eedbr | flooding (comparison baselines)

    CommandLine cmd;
    cmd.AddValue("routing", "Routing protocol: vbf (RL self-healing VBF) | dbr | eedbr | flooding", routing);
    cmd.AddValue("scenario", "sparse | dense | linear | random3d | multi-cand | double-fail | no-candidate | custom", scenario);
    cmd.AddValue("customTopologyPath", "Path to exported custom topology JSON file", customTopologyPath);
    cmd.AddValue("runNumber", "RngRun seed index", runNumber);
    cmd.AddValue("simStop", "Simulation end time (s)", simStop);
    cmd.AddValue("range", "Acoustic transmission range (m)", range);
    cmd.AddValue("selfHealing", "Enable multi-candidate RL self-healing (default true)", selfHealing);
    cmd.AddValue("continuousLearning", "Enable continuous Q-learning updates (default true)", continuousLearning);
    cmd.AddValue("trafficLoad", "Traffic load: normal | high", trafficLoad);
    cmd.AddValue("packetCount", "Exact number of packets to generate (0 = unbounded up to simStop)", packetCount);
    cmd.AddValue("packetInterval", "Packet generation interval in seconds (0 = use trafficLoad)", packetInterval);
    cmd.AddValue("failurePattern", "Failure pattern: none | single | multiple", failurePattern);
    cmd.AddValue("lowEnergyRelay", "Reduce relay energy to 15J", lowEnergyRelay);
    cmd.AddValue("rlWeight", "Share of learned Q in next-hop score: (1-w)*heuristic + w*Q (default 0.4)", rlWeight);
    cmd.AddValue("use16States", "Use 16-state multi-tier energy model (default true)", use16States);
    cmd.AddValue("loadQTablePath", "Path to load initial Q-table", loadQTablePath);
    cmd.AddValue("saveQTablePath", "Path to save learned Q-table", saveQTablePath);
    cmd.Parse(argc, argv);

    double effectiveInterval = 2.0;
    if (packetInterval > 0.0)
    {
        effectiveInterval = packetInterval;
        double calcRate = (static_cast<double>(packetSize) * 8.0) / packetInterval;
        dataRate = std::max<uint32_t>(1, static_cast<uint32_t>(std::round(calcRate)));
    }
    else if (trafficLoad == "high")
    {
        dataRate = 640; // 0.5s interval
        effectiveInterval = 0.5;
        if (packetCount == 0 && simStop > 50.0) simStop = 50.0;
    }

    if (packetCount > 0)
    {
        // Ensure simulation runs long enough for 3.0s warmup, exact TX window, and post-TX ACK/recovery tail
        double minRequiredStop = 3.0 + (static_cast<double>(packetCount) * effectiveInterval) + 12.0;
        if (simStop < minRequiredStop)
        {
            simStop = minRequiredStop;
        }
    }

    Config::SetDefault("ns3::AquaSimVBF::EnableContinuousLearning", BooleanValue(continuousLearning));
    Config::SetDefault("ns3::AquaSimVBF::RLWeight", DoubleValue(rlWeight));
    Config::SetDefault("ns3::AquaSimVBF::Use16StateModel", BooleanValue(use16States));
    if (!loadQTablePath.empty())
    {
        Config::SetDefault("ns3::AquaSimVBF::LoadQTablePath", StringValue(loadQTablePath));
    }

    if (!customTopologyPath.empty())
    {
        scenario = "custom";
    }

    std::cout << "[SIM-MODE] Scenario=" << scenario
              << " ContinuousLearning=" << (continuousLearning ? "TRUE" : "FALSE")
              << " RLWeight=" << rlWeight
              << " StateModel=" << (use16States ? "16-STATE" : "8-STATE")
              << " Traffic=" << trafficLoad
              << " PacketCount=" << packetCount
              << " PacketInterval=" << effectiveInterval
              << " SimStop=" << simStop
              << " Failure=" << failurePattern
              << " LowEnergy=" << (lowEnergyRelay ? "TRUE" : "FALSE")
              << " Range=" << range
              << " CustomTopo=" << (customTopologyPath.empty() ? "NONE" : customTopologyPath)
              << " Run=" << runNumber << std::endl;

    RngSeedManager::SetSeed(1);
    RngSeedManager::SetRun(runNumber);

    Vector targetPos;
    std::vector<NodeSpec> specs;
    std::vector<std::pair<uint16_t, double>> customFailures;

    if (!customTopologyPath.empty())
    {
        std::string err;
        if (!LoadCustomTopologyJson(customTopologyPath, specs, targetPos, customFailures, range, err))
        {
            std::cerr << "\n======================================================\n"
                      << "[CUSTOM-TOPO-ERROR] Failed to load custom topology:\n"
                      << "  File: " << customTopologyPath << "\n"
                      << "  Reason: " << err << "\n"
                      << "======================================================\n" << std::endl;
            exit(1);
        }
        std::cout << "[CUSTOM-TOPO-LOADED] Loaded " << specs.size() << " nodes from " << customTopologyPath << std::endl;
        std::cout << "[CUSTOM-TOPO-CONFIG] Source Node=" << specs[0].addr 
                  << " Pos=(" << specs[0].pos.x << "," << specs[0].pos.y << "," << specs[0].pos.z << ")" << std::endl;
        std::cout << "[CUSTOM-TOPO-CONFIG] Sink Node=" << specs.back().addr 
                  << " Pos=(" << specs.back().pos.x << "," << specs.back().pos.y << "," << specs.back().pos.z << ")" << std::endl;
        for (const auto &cf : customFailures)
        {
            std::cout << "[CUSTOM-TOPO-FAILURE-SCHEDULE] Node=" << cf.first << " FailTime=" << cf.second << "s" << std::endl;
        }
    }
    else if (scenario == "no-candidate")
    {
        targetPos = Vector(520, 50, 40);
        specs = {
            {42, Vector(50, 50, 10),   100.0, "Source"},
            {17, Vector(200, 50, 20),  100.0, "Hub"},
            {8,  Vector(350, 50, 30),  100.0, "OnlyRelay_Fails"},
            {99, targetPos,            100.0, "Sink"}
        };
        if (simStop > 45.0) simStop = 42.0;
    }
    else if (scenario == "multi-cand" || scenario == "double-fail")
    {
        targetPos = Vector(560, 200, 80);
        specs = {
            {14, Vector(40, 200, 20),  100.0, "Source"},
            {7,  Vector(190, 200, 30), 100.0, "Hub"},
            {19, Vector(340, 200, 45), 100.0, "Primary_Fails20s"},
            {3,  Vector(365, 215, 50),  15.0,  "ClosestLowEnergy"},
            {23, Vector(335, 165, 45), 100.0, "HealthyOptimal_Fails45s_in_double"},
            {9,  Vector(325, 240, 45),  60.0,  "BackupDetour"},
            {11, targetPos,            100.0, "Sink"}
        };
    }
    else if (scenario == "sparse")
    {
        // 12-node sparse bottleneck topology
        targetPos = Vector(550, 200, 80);
        specs = {
            {0,  Vector(50, 200, 20),  100.0, "Source"},
            {1,  Vector(180, 160, 30), 100.0, "PrimaryRelay1"},
            {2,  Vector(340, 160, 45), 100.0, "PrimaryRelay2_Fails20s"},
            {3,  Vector(460, 180, 60), 100.0, "PrimaryRelay3"},
            {4,  Vector(180, 260, 30), 100.0, "SparseDetour1"},
            {5,  Vector(340, 270, 45), 100.0, "SparseDetour2_Fails45s"},
            {6,  Vector(460, 240, 60), 100.0, "SparseDetour3"},
            {7,  Vector(140, 70, 10),  100.0, "Peripheral1"},
            {8,  Vector(280, 50, 20),  100.0, "Peripheral2"},
            {9,  Vector(200, 350, 25), 100.0, "Peripheral3"},
            {10, Vector(360, 360, 35), 100.0, "Peripheral4"},
            {11, targetPos,            100.0, "Sink"}
        };
    }
    else if (scenario == "dense")
    {
        // 12-node dense multi-candidate cluster topology
        targetPos = Vector(550, 200, 80);
        specs = {
            {0,  Vector(50, 200, 20),  100.0, "Source"},
            {1,  Vector(180, 180, 30), 100.0, "Tier1_A"},
            {2,  Vector(190, 220, 30), 100.0, "Tier1_B"},
            {3,  Vector(200, 200, 40), 100.0, "Tier1_C"},
            {4,  Vector(330, 170, 45), 100.0, "Tier2_Primary_Fails20s"},
            {5,  Vector(340, 200, 45), 100.0, "Tier2_Backup_Fails45s"},
            {6,  Vector(350, 230, 45), 100.0, "Tier2_Alt"},
            {7,  Vector(340, 190, 60), 100.0, "Tier2_Detour"},
            {8,  Vector(450, 180, 60), 100.0, "Tier3_A"},
            {9,  Vector(460, 220, 60), 100.0, "Tier3_B"},
            {10, Vector(450, 200, 70), 100.0, "Tier3_C"},
            {11, targetPos,            100.0, "Sink"}
        };
    }
    else if (scenario == "linear")
    {
        // 12-node pipeline corridor topology
        targetPos = Vector(600, 100, 75);
        specs = {
            {0,  Vector(50, 100, 20),  100.0, "Source"},
            {1,  Vector(100, 100, 25), 100.0, "Relay1"},
            {2,  Vector(150, 100, 30), 100.0, "Relay2"},
            {3,  Vector(200, 100, 35), 100.0, "Relay3"},
            {4,  Vector(250, 100, 40), 100.0, "Relay4_Fails20s"},
            {5,  Vector(300, 100, 45), 100.0, "Relay5_Fails45s"},
            {6,  Vector(350, 100, 50), 100.0, "Relay6"},
            {7,  Vector(400, 100, 55), 100.0, "Relay7"},
            {8,  Vector(450, 100, 60), 100.0, "Relay8"},
            {9,  Vector(500, 100, 65), 100.0, "Relay9"},
            {10, Vector(550, 100, 70), 100.0, "Relay10"},
            {11, targetPos,            100.0, "Sink"}
        };
    }
    else if (scenario == "random3d")
    {
        // 12-node 3D underwater topology
        targetPos = Vector(560, 250, 120);
        specs = {
            {0,  Vector(50, 150, 20),  100.0, "Source"},
            {1,  Vector(160, 120, 40), 100.0, "R3D_1"},
            {2,  Vector(175, 230, 35), 100.0, "R3D_2"},
            {3,  Vector(210, 180, 55), 100.0, "R3D_3"},
            {4,  Vector(310, 140, 50), 100.0, "R3D_4_Fails20s"},
            {5,  Vector(330, 220, 65), 100.0, "R3D_5_Fails45s"},
            {6,  Vector(350, 290, 80), 100.0, "R3D_6"},
            {7,  Vector(290, 260, 45), 100.0, "R3D_7"},
            {8,  Vector(440, 170, 75), 100.0, "R3D_8"},
            {9,  Vector(460, 250, 95), 100.0, "R3D_9"},
            {10, Vector(470, 210, 110), 100.0, "R3D_10"},
            {11, targetPos,            100.0, "Sink"}
        };
    }

    if (lowEnergyRelay)
    {
        for (auto &sp : specs)
        {
            if (sp.role.find("Primary") != std::string::npos || sp.role.find("Fails20s") != std::string::npos)
            {
                sp.residualEnergy = 15.0;
                std::cout << "[LOW-ENERGY-RELAY] Node=" << sp.addr << " Energy=" << sp.residualEnergy << "J" << std::endl;
            }
        }
    }

    NodeContainer allNodes;
    allNodes.Create(specs.size());

    PacketSocketHelper socketHelper;
    socketHelper.Install(allNodes);

    AquaSimChannelHelper channel = AquaSimChannelHelper::Default();
    channel.SetPropagation("ns3::AquaSimRangePropagation");

    AquaSimHelper asHelper = AquaSimHelper::Default();
    asHelper.SetChannel(channel.Create());
    asHelper.SetMac("ns3::AquaSimBroadcastMac");
    if (routing == "dbr")
    {
        asHelper.SetRouting("ns3::AquaSimDBR", "MaxRange", DoubleValue(range));
    }
    else if (routing == "eedbr")
    {
        asHelper.SetRouting("ns3::AquaSimEEDBR",
                            "MaxRange", DoubleValue(range),
                            "TMax", DoubleValue(0.2),
                            "PriorityStep", DoubleValue(0.05),
                            "InitialEnergy", DoubleValue(100.0));
    }
    else if (routing == "flooding")
    {
        asHelper.SetRouting("ns3::AquaSimFloodingRouting");
    }
    else
    {
        asHelper.SetRouting(
            "ns3::AquaSimVBF",
            "Width", DoubleValue(100.0),
            "HopByHop", IntegerValue(0),
            "TargetPos", Vector3DValue(targetPos),
            "AckTimeout", DoubleValue(2.5),
            "SelfHealing", BooleanValue(selfHealing),
            "BeaconInterval", DoubleValue(8.0),
            "FaultThreshold", UintegerValue(2));
    }
    std::cout << "[ROUTING] Protocol=" << routing << std::endl;
    asHelper.SetEnergyModel(
        "ns3::AquaSimEnergyModel",
        "RxPower", DoubleValue(0.75),
        "TxPower", DoubleValue(2.0),
        "InitialEnergy", DoubleValue(100.0),
        "IdlePower", DoubleValue(0.008));

    NetDeviceContainer devices;
    Ptr<ListPositionAllocator> posAlloc = CreateObject<ListPositionAllocator>();
    for (uint32_t i = 0; i < specs.size(); ++i)
    {
        Ptr<AquaSimNetDevice> dev = CreateObject<AquaSimNetDevice>();
        Ptr<AquaSimNetDevice> created = asHelper.Create(allNodes.Get(i), dev);
        created->SetAddress(AquaSimAddress(specs[i].addr));
        double nodeRange = (specs[i].txRange > 0.0) ? specs[i].txRange : range;
        created->GetPhy()->SetTransRange(nodeRange);
        created->EnergyModel()->SetEnergy(specs[i].residualEnergy);
        devices.Add(created);
        posAlloc->Add(specs[i].pos);

        Ptr<AquaSimVBF> vbf = DynamicCast<AquaSimVBF>(created->GetRouting());
        if (vbf)
        {
            vbf->SetAttribute("RLWeight", DoubleValue(rlWeight));
            vbf->SetAttribute("Use16StateModel", BooleanValue(use16States));
            if (!loadQTablePath.empty())
            {
                vbf->SetAttribute("LoadQTablePath", StringValue(loadQTablePath));
            }
        }

        std::cout << "[INIT-NODE] ContainerIdx=" << i
                  << " Addr=" << specs[i].addr
                  << " Pos=(" << specs[i].pos.x << "," << specs[i].pos.y << "," << specs[i].pos.z << ")"
                  << " Energy=" << specs[i].residualEnergy << "J"
                  << " Range=" << nodeRange << "m"
                  << " Role=" << specs[i].role
                  << std::endl;
    }

    MobilityHelper mobility;
    mobility.SetMobilityModel("ns3::ConstantPositionMobilityModel");
    mobility.SetPositionAllocator(posAlloc);
    mobility.Install(allNodes);

    // Configure CBR source on index 0 -> Sink on last index
    Ptr<Node> srcNode = allNodes.Get(0);
    Ptr<Node> sinkNode = allNodes.Get(specs.size() - 1);
    Ptr<NetDevice> sinkDev = devices.Get(specs.size() - 1);

    PacketSocketAddress socket;
    socket.SetAllDevices();
    socket.SetPhysicalAddress(sinkDev->GetAddress());
    socket.SetProtocol(0);

    OnOffHelper app("ns3::PacketSocketFactory", Address(socket));
    app.SetAttribute("OnTime", StringValue("ns3::ConstantRandomVariable[Constant=1.0]"));
    app.SetAttribute("OffTime", StringValue("ns3::ConstantRandomVariable[Constant=0.0]"));
    app.SetAttribute("DataRate", DataRateValue(dataRate));
    app.SetAttribute("PacketSize", UintegerValue(packetSize));
    if (packetCount > 0)
    {
        app.SetAttribute("MaxBytes", UintegerValue(packetCount * packetSize));
    }

    ApplicationContainer apps = app.Install(srcNode);
    apps.Start(Seconds(3.0));
    apps.Stop(Seconds(simStop - 4.0));
    apps.Get(0)->TraceConnectWithoutContext("Tx", MakeCallback(&SourceTxTrace));

    Ptr<Socket> sinkSocket = Socket::CreateSocket(
        sinkNode, TypeId::LookupByName("ns3::PacketSocketFactory"));
    sinkSocket->Bind(socket);
    sinkSocket->SetRecvCallback(MakeCallback(&SinkRxCallback));

    Ptr<AquaSimNetDevice> sinkAquaDev = DynamicCast<AquaSimNetDevice>(sinkDev);
    if (sinkAquaDev && sinkAquaDev->GetRouting())
    {
        sinkAquaDev->GetRouting()->TraceConnectWithoutContext(
            "PacketReceived", MakeCallback(&SinkRoutingRxTrace));
    }

    // Schedule failure events based on scenario and failurePattern
    if (!customTopologyPath.empty())
    {
        if (!customFailures.empty())
        {
            g_fail1Time = customFailures[0].second;
            if (customFailures.size() > 1) g_fail2Time = customFailures[1].second;
            for (const auto &cf : customFailures)
            {
                bool found = false;
                for (size_t i = 0; i < specs.size(); ++i)
                {
                    if (specs[i].addr == cf.first)
                    {
                        Ptr<AquaSimNetDevice> fd = DynamicCast<AquaSimNetDevice>(devices.Get(i));
                        Simulator::Schedule(Seconds(cf.second), &FailNode, fd, specs[i].addr);
                        std::cout << "[SCHEDULED-CUSTOM-FAIL] Scheduled failure for Node " << cf.first
                                  << " at t=" << cf.second << "s" << std::endl;
                        found = true;
                        break;
                    }
                }
                if (!found)
                {
                    std::cerr << "[CUSTOM-TOPO-WARN] Scheduled failure for unknown node " << cf.first << std::endl;
                }
            }
        }
    }
    else if (scenario == "no-candidate")
    {
        g_fail1Time = 16.0;
        Ptr<AquaSimNetDevice> failDev = DynamicCast<AquaSimNetDevice>(devices.Get(2));
        Simulator::Schedule(Seconds(g_fail1Time), &FailNode, failDev, specs[2].addr);
    }
    else if (scenario == "double-fail")
    {
        g_fail1Time = 20.0;
        g_fail2Time = 50.0;
        Ptr<AquaSimNetDevice> failDev1 = DynamicCast<AquaSimNetDevice>(devices.Get(2));
        Ptr<AquaSimNetDevice> failDev2 = DynamicCast<AquaSimNetDevice>(devices.Get(4));
        Simulator::Schedule(Seconds(g_fail1Time), &FailNode, failDev1, specs[2].addr);
        Simulator::Schedule(Seconds(g_fail2Time), &FailNode, failDev2, specs[4].addr);
    }
    else if (scenario == "multi-cand")
    {
        g_fail1Time = 20.0;
        Ptr<AquaSimNetDevice> failDev1 = DynamicCast<AquaSimNetDevice>(devices.Get(2));
        Simulator::Schedule(Seconds(g_fail1Time), &FailNode, failDev1, specs[2].addr);
    }
    else
    {
        // Topology evaluation (sparse, dense, linear, random3d)
        if (failurePattern == "single" || failurePattern == "multiple")
        {
            g_fail1Time = 20.0;
            for (size_t i = 0; i < specs.size(); ++i)
            {
                if (specs[i].role.find("Fails20s") != std::string::npos)
                {
                    Ptr<AquaSimNetDevice> fd = DynamicCast<AquaSimNetDevice>(devices.Get(i));
                    Simulator::Schedule(Seconds(g_fail1Time), &FailNode, fd, specs[i].addr);
                    break;
                }
            }
        }
        if (failurePattern == "multiple")
        {
            g_fail2Time = 45.0;
            for (size_t i = 0; i < specs.size(); ++i)
            {
                if (specs[i].role.find("Fails45s") != std::string::npos)
                {
                    Ptr<AquaSimNetDevice> fd = DynamicCast<AquaSimNetDevice>(devices.Get(i));
                    Simulator::Schedule(Seconds(g_fail2Time), &FailNode, fd, specs[i].addr);
                    break;
                }
            }
        }
    }

    if (!loadQTablePath.empty())
    {
        for (uint32_t i = 0; i < specs.size(); ++i)
        {
            Ptr<AquaSimNetDevice> dev = DynamicCast<AquaSimNetDevice>(devices.Get(i));
            if (dev && dev->GetRouting())
            {
                Ptr<AquaSimVBF> vbf = DynamicCast<AquaSimVBF>(dev->GetRouting());
                if (vbf)
                {
                    vbf->LoadQTable(loadQTablePath);
                }
            }
        }
    }

    Simulator::Stop(Seconds(simStop));
    Simulator::Run();

    Ptr<AquaSimVBF> bestVbf = nullptr;
    uint32_t maxUpdates = 0;
    int bestId = -1;
    for (uint32_t i = 0; i < specs.size(); ++i)
    {
        Ptr<AquaSimNetDevice> dev = DynamicCast<AquaSimNetDevice>(devices.Get(i));
        if (dev && dev->GetRouting())
        {
            Ptr<AquaSimVBF> vbf = DynamicCast<AquaSimVBF>(dev->GetRouting());
            if (vbf)
            {
                if (vbf->GetQUpdatesCount() > maxUpdates)
                {
                    maxUpdates = vbf->GetQUpdatesCount();
                    bestVbf = vbf;
                    bestId = specs[i].addr;
                }
            }
        }
    }
    if (!bestVbf && specs.size() > 1)
    {
        Ptr<AquaSimNetDevice> dev = DynamicCast<AquaSimNetDevice>(devices.Get(1));
        if (dev && dev->GetRouting())
        {
            bestVbf = DynamicCast<AquaSimVBF>(dev->GetRouting());
            bestId = specs[1].addr;
        }
    }
    if (bestVbf)
    {
        bestVbf->PrintRLStats();
        std::cout << "[MOST-ACTIVE-LEARNER] Node=" << bestId << " Updates=" << maxUpdates << std::endl;
    }

    // Save the learned Q-tables of ALL nodes into one file (one NODE section per node),
    // so the next simulation can start from what every node has learned.
    if (!saveQTablePath.empty())
    {
        std::ofstream qout(saveQTablePath.c_str());
        if (!qout.is_open())
        {
            std::cout << "[Q-TABLE-SAVE-FAIL] Cannot open: " << saveQTablePath << std::endl;
        }
        else
        {
            qout << "MODEL " << (use16States ? "16_STATE" : "8_STATE") << "\n";
            qout << "FORMAT PER_NODE_V2\n";
            uint32_t savedNodes = 0;
            for (uint32_t i = 0; i < specs.size(); ++i)
            {
                Ptr<AquaSimNetDevice> dev = DynamicCast<AquaSimNetDevice>(devices.Get(i));
                Ptr<AquaSimVBF> vbf = (dev && dev->GetRouting()) ? DynamicCast<AquaSimVBF>(dev->GetRouting()) : nullptr;
                if (vbf)
                {
                    vbf->WriteNodeQTable(qout);
                    savedNodes++;
                }
            }
            qout.close();
            std::cout << "[Q-TABLE-SAVED-ALL] Nodes=" << savedNodes << " Path=" << saveQTablePath << std::endl;
        }
    }

    // Final learned neighbour Q-values of every node (the "after" table)
    for (uint32_t i = 0; i < specs.size(); ++i)
    {
        Ptr<AquaSimNetDevice> dev = DynamicCast<AquaSimNetDevice>(devices.Get(i));
        Ptr<AquaSimVBF> vbf = (dev && dev->GetRouting()) ? DynamicCast<AquaSimVBF>(dev->GetRouting()) : nullptr;
        if (vbf)
        {
            std::ostringstream tmp;
            vbf->WriteNodeQTable(tmp);
            std::istringstream rd(tmp.str());
            std::string tag;
            while (rd >> tag)
            {
                if (tag == "NBQ")
                {
                    uint32_t nb; double q;
                    rd >> nb >> q;
                    std::cout << "[NBQ-FINAL] Node=" << specs[i].addr << " Neighbor=" << nb << " Q=" << q << std::endl;
                }
            }
        }
    }

    std::cout << "\n[VERIFY-SUMMARY] Scenario=" << scenario
              << " SelfHealing=" << (selfHealing ? "ON" : "OFF")
              << " SourceTX=" << g_sourceTxCount
              << " SinkRX=" << g_sinkRxCount
              << " PreFailRX=" << g_preFailRxCount
              << " PostFail1RX=" << g_postFail1RxCount
              << " PostFail2RX=" << g_postFail2RxCount
              << std::endl;

    std::cout << "\n--- Node Energy Report ---\n";
    double totalConsumed = 0.0;
    for (uint32_t i = 0; i < specs.size(); ++i)
    {
        Ptr<AquaSimNetDevice> dev = DynamicCast<AquaSimNetDevice>(devices.Get(i));
        if (dev && dev->EnergyModel())
        {
            double initE = specs[i].residualEnergy;
            double remE = dev->EnergyModel()->GetEnergy();
            double consE = initE - remE;
            totalConsumed += consE;
            std::cout << "Node " << specs[i].addr
                      << " (" << specs[i].role << ")"
                      << " | Initial: " << initE << " J"
                      << " | Remaining: " << remE << " J"
                      << " | Consumed: " << consE << " J"
                      << std::endl;
        }
    }
    std::cout << "Total Network Energy Consumed: " << totalConsumed << " J\n" << std::endl;

    Simulator::Destroy();

    return 0;
}
