/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
/*
 * Copyright (c) 2016 University of Connecticut
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License version 2 as
 * published by the Free Software Foundation;
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 *
 * Author: Robert Martin <robert.martin@engr.uconn.edu>
 */

#ifndef AQUA_SIM_ROUTING_VBF_H
#define AQUA_SIM_ROUTING_VBF_H

#include "aqua-sim-routing.h"
#include "aqua-sim-address.h"
#include "aqua-sim-datastructure.h"
#include "aqua-sim-channel.h"
#include "ns3/vector.h"
#include "ns3/random-variable-stream.h"
#include "ns3/packet.h"
#include "ns3/event-id.h"
#include "ns3/nstime.h"

#include <deque>
#include <map>
#include <set>
#include <vector>

namespace ns3 {

class VBHeader;

/**
 * \brief Packet tag carrying designated next-hop relay, visited forwarding
 * history, and live sender metrics across arbitrary node IDs without altering
 * legacy VBHeader serialization when SelfHealing is disabled.
 */
class VbfRouteTag : public Tag
{
public:
  static const uint8_t MAX_VISITED = 24;
  static const uint16_t UNSET_ADDR = 0xFFFF;

  VbfRouteTag();

  static TypeId GetTypeId(void);
  virtual TypeId GetInstanceTypeId(void) const;
  virtual uint32_t GetSerializedSize(void) const;
  virtual void Serialize(TagBuffer i) const;
  virtual void Deserialize(TagBuffer i);
  virtual void Print(std::ostream &os) const;

  void SetDesignatedNextHop(uint16_t addr) { m_designatedNextHop = addr; }
  uint16_t GetDesignatedNextHop() const { return m_designatedNextHop; }

  void SetAvoidedNeighbor(uint16_t addr) { m_avoidedNeighbor = addr; }
  uint16_t GetAvoidedNeighbor() const { return m_avoidedNeighbor; }

  void SetRecoveryFlag(uint8_t flag) { m_recoveryFlag = flag; }
  uint8_t GetRecoveryFlag() const { return m_recoveryFlag; }

  void SetBeaconFlag(uint8_t flag) { m_beaconFlag = flag; }
  uint8_t IsBeacon() const { return m_beaconFlag; }

  void SetSenderPos(Vector pos) { m_senderPos = pos; }
  Vector GetSenderPos() const { return m_senderPos; }

  void SetSenderEnergy(double e) { m_senderEnergy = e; }
  double GetSenderEnergy() const { return m_senderEnergy; }

  void SetSenderInitEnergy(double e) { m_senderInitEnergy = e; }
  double GetSenderInitEnergy() const { return m_senderInitEnergy; }

  void SetSenderTxRange(double r) { m_senderTxRange = r; }
  double GetSenderTxRange() const { return m_senderTxRange; }

  // Best learned Q-value of the sender towards its own next hops
  // ("how good is my onward route"). The receiver uses it as the
  // discounted future term when it updates Q(receiver -> sender).
  void SetSenderBestQ(double q) { m_senderBestQ = q; }
  double GetSenderBestQ() const { return m_senderBestQ; }

  void AddVisited(uint16_t addr);
  bool HasVisited(uint16_t addr) const;
  uint8_t GetVisitedCount() const { return m_visitedCount; }
  uint16_t GetVisitedAt(uint8_t idx) const { return (idx < m_visitedCount) ? m_visited[idx] : UNSET_ADDR; }

private:
  uint16_t m_designatedNextHop;
  uint16_t m_avoidedNeighbor;
  uint8_t m_recoveryFlag;
  uint8_t m_beaconFlag;
  Vector m_senderPos;
  double m_senderEnergy;
  double m_senderInitEnergy;
  double m_senderTxRange;
  double m_senderBestQ;
  uint8_t m_visitedCount;
  uint16_t m_visited[MAX_VISITED];
};

struct vbf_neighborhood{
  int number;
  Vector neighbor[MAX_NEIGHBOR];
};

typedef std::pair<AquaSimAddress, unsigned int> hash_entry;

/**
 * \ingroup aqua-sim-ng
 *
 * \brief Packet Hash table for VBF to assist in specialized tables.
 */
class AquaSimPktHashTable {
public:
  std::map<hash_entry,vbf_neighborhood*> m_htable;
  //std::map<hash_t, hash_entry> m_htable;

  AquaSimPktHashTable();
  ~AquaSimPktHashTable();

  int  m_windowSize;
  void Reset();
  void PutInHash(AquaSimAddress sAddr, unsigned int pkNum);
  void PutInHash(AquaSimAddress sAddr, unsigned int pkNum, Vector p);
  vbf_neighborhood* GetHash(AquaSimAddress senderAddr, unsigned int pkt_num);
//private:
//int lower_counter;
};  // class AquaSimPktHashTable

/**
 * \brief Packet Hash table for VBF to assist in specialized tables.
 */
class AquaSimDataHashTable {
public:
  std::map<int*,int*> m_htable;
  //Tcl_HashTable htable;

  AquaSimDataHashTable();
  ~AquaSimDataHashTable();

  void Reset();
  void PutInHash(int *attr);
  int* GetHash(int *attr);
};  // class AquaSimDataHashTable

/**
 * \brief Vector Based Forwarding
 * http://engr.uconn.edu/~jcui/UWSN_papers/vbf_networking2006.pdf
 */
class AquaSimVBF : public AquaSimRouting {
public:
  AquaSimVBF();
  static TypeId GetTypeId(void);
  int64_t AssignStreams (int64_t stream);

  virtual bool Recv(Ptr<Packet> packet, const Address &dest, uint16_t protocolNumber);
  virtual void SetNetDevice(Ptr<AquaSimNetDevice> device);

  void SetTargetPos(Vector pos);
  void SaveQTable(const std::string &path);
  void LoadQTable(const std::string &path);
  // Per-node Q-table persistence: every node writes its own "NODE <addr>" section
  void WriteNodeQTable(std::ostream &out);
  double GetBestNeighborQ() const;
  uint32_t GetQUpdatesCount() const { return m_qUpdatesCount; }
  void SetRLWeight(double weight) { m_rlWeight = weight; }
  double GetRLWeight() const { return m_rlWeight; }
  void SetUse16StateModel(bool use16) { m_use16States = use16; }
  bool GetUse16StateModel() const { return m_use16States; }
  uint32_t GetStateVisits(int state) const {
    auto it = m_stateVisits.find(state);
    return it != m_stateVisits.end() ? it->second : 0;
  }
  void PrintRLStats();
  // AquaSimVBF_Entry routing_table[MAX_DATA_TYPE];

protected:
  int m_pkCount;
  int m_counter;
  int m_hopByHop;
  int m_enableRouting;   //if true, VBF can perform routing functionality. Otherwise, not perform
  //int m_useOverhear;
  double m_priority;
  bool m_measureStatus;
  // int m_portNumber;
  AquaSimPktHashTable PktTable;
  AquaSimPktHashTable SourceTable;
  AquaSimPktHashTable Target_discoveryTable;
  AquaSimPktHashTable SinkTable;

  double m_width;
  // the width is used to test if the node is close enough to the path specified by the packet
  Vector m_targetPos;
  Ptr<UniformRandomVariable> m_rand;

// Reinforcement Learning experience record
struct RLExperience {
    int state;
    int action;
    double progress;
    double energy;
    AquaSimAddress intendedNextHop;
    int candState;
    Ptr<Packet> savedPkt;
    uint8_t retryCount;
    double sentTime;
};

enum NeighborHealthState {
    NEIGHBOR_HEALTHY = 0,
    NEIGHBOR_SUSPECT = 1,
    NEIGHBOR_FAILED = 2,
    NEIGHBOR_RECOVERING = 3
};

enum NeighborObsType {
    OBS_BEACON = 0,
    OBS_DATA_FWD = 1,
    OBS_ACK = 2
};

// Dynamic 1-hop neighbor tracking entry for arbitrary node IDs and layouts
struct NeighborEntry {
    AquaSimAddress addr;
    Vector position;
    double residualEnergy;
    double initialEnergy;
    double txRange;
    double lastHeardTime;
    double lastDataOrAckTime;
    double linkQualityEWMA;
    uint32_t ackSuccessCount;
    uint32_t ackTimeoutCount;
    uint32_t consecutiveTimeouts;
    bool isFailed;
    double blacklistedUntil;
    NeighborHealthState healthState;
    uint32_t recoveryBeaconCount;
    uint32_t recoveryCommCount;
    double lastBeaconCountedTime;
};

// Multi-criteria evaluation record for every eligible forwarding candidate
struct CandidateEval {
    AquaSimAddress addr;
    double distToNode;
    double distToSink;
    double progress;
    double progressScore;
    double energyScore;
    double linkScore;
    double rangeScore;
    double eligScore;
    double compositeScore;
    int candState;
    double qValue;
    double rlTotalScore;
};

  // Reinforcement Learning actions
  enum RLAction {
    RL_FORWARD = 0,
    RL_DEFER = 1,
    RL_AVOID = 2
  };

  // Q-learning parameters
  std::map<std::pair<int, int>, double> m_qTable;
std::map<std::pair<int, unsigned int>, RLExperience> m_rlExperiences;
  double m_learningRate;
  double m_discountFactor;
  double m_epsilon;
  bool m_enableContinuousLearning;
  uint32_t m_qUpdatesCount;
  double m_cumulativeReward;
  uint32_t m_rewardEventsCount;
  uint32_t m_fwdActionCount;
  uint32_t m_defActionCount;
  uint32_t m_avdActionCount;

  std::string m_loadQTablePath;
  std::string m_saveQTablePath;

// Q-learning functions
  void InitializeQTable();
  int GetRLState(double energy, double progress);
  int SelectRLAction(int state);
  void RecordEnvironmentalReward(int state, int action, double reward, int nextState);
  void UpdateQTable(int state, int action, double reward, int nextState);

// RL feedback functions
void SendRLFeedback(AquaSimAddress forwarder,
                    uint32_t packetId,
                    uint8_t status);

void ProcessRLFeedback(Ptr<Packet> packet);
void AckTimeout(int nodeId, uint32_t packetId);

  // ACK timeout duration in seconds
  double m_ackTimeout;

  // Lightweight consecutive ACK timeout counter for downstream fault awareness
  uint32_t m_consecutiveTimeouts;

  // Diagnostic counters
  uint32_t m_acksSentCount;
  uint32_t m_acksRecvCount;
  uint32_t m_ackTimeoutsCount;
  uint32_t m_duplicateAcksCount;
  uint32_t m_positiveRewardsCount;
  uint32_t m_negativeRewardsCount;
  uint32_t m_qUpdatesForwardCount;
  uint32_t m_qUpdatesDeferCount;
  uint32_t m_qUpdatesAvoidCount;
  uint32_t m_recreatedExperiencesBlocked;
  std::map<int, uint32_t> m_stateVisits;

  // History tracking to prevent re-creation of completed experiences
  std::map<std::pair<int, uint32_t>, Time> m_completedExperiences;

  // Safe tracking of scheduled ACK timeout events for cancellation and disposal
  std::map<std::pair<int, uint32_t>, EventId> m_ackTimeoutEvents;

  // Multi-candidate self-healing configuration and state
  bool m_selfHealing;
  bool m_enableRlSelection;
  bool m_use16States;
  double m_rlWeight;
  double m_beaconInterval;
  double m_neighborExpiry;
  uint32_t m_faultThreshold;
  double m_blacklistDuration;
  double m_minResidualEnergy;
  double m_startupGraceTime;
  uint32_t m_recoveryBeaconThreshold;
  uint32_t m_recoveryCommThreshold;
  double m_dupCacheTtl;
  uint32_t m_dupCacheMaxEntries;
  double m_lastControlOrDataTxTime;

  std::map<uint16_t, NeighborEntry> m_neighborTable;
  std::map<uint16_t, double> m_neighborQ;
  double m_lastFeedbackBestQ;   // onward best-Q reported by the neighbour that just ACKed
  std::map<int, double> m_candStateQ;
  std::map<hash_entry, double> m_seenDataPkts;
  std::deque<std::pair<double, hash_entry>> m_seenDataOrder;
  EventId m_beaconEvent;
  uint32_t m_recoverySuccessCount;
  uint32_t m_recoveryFailuresCount;
  uint32_t m_candidatesEvaluatedTotal;
  uint32_t m_dupSuppressedCount;
  uint32_t m_beaconsSentCount;
  uint32_t m_beaconsDeferredCount;
  uint32_t m_neighborRecoveryCount;

  void ScheduleInitialBeacon();
  void SendNeighborBeacon();
  void ProcessNeighborBeacon(Ptr<Packet> packet, const VbfRouteTag &rtag);
  bool CheckAndRecordSeenData(AquaSimAddress senderAddr, uint32_t pkNum);
  void UpdateNeighborObservation(
      AquaSimAddress addr,
      Vector pos,
      double resEnergy,
      double initEnergy,
      double txRange,
      NeighborObsType obsType = OBS_BEACON);
  void ApplyAckFeedback(int currentNodeId, uint32_t packetId, AquaSimAddress responder, uint8_t status);
  double PointToSegmentDistance(Vector p, Vector a, Vector b) const;
  int ComputeCandidateState(const CandidateEval &cand) const;
  std::vector<CandidateEval> DiscoverAndEvaluateCandidates(
      AquaSimAddress ownAddr,
      Vector myPos,
      double myTxRange,
      VBHeader &vbh,
      const VbfRouteTag &rtag,
      AquaSimAddress avoidedAddr,
      bool isRecovery);
  CandidateEval SelectCandidateRL(
      const std::vector<CandidateEval> &candidates,
      int ownId,
      uint32_t pkNum,
      bool isRecovery);
  void HandleSelfHealingData(Ptr<Packet> pkt);
  void AttemptLocalRecovery(
      Ptr<Packet> savedPkt,
      int nodeId,
      uint32_t packetId,
      AquaSimAddress failedNeighbor,
      uint8_t nextRetryCount);

  void CleanupCompletedExperiences();

  void Terminate();
  void Reset();
  void ConsiderNew(Ptr<Packet> pkt);
  void SetDelayTimer(Ptr<Packet>,double);
  void Timeout(Ptr<Packet>);
  double Advance(Ptr<Packet> );
  double Distance(Ptr<Packet> );
  double Projection(Ptr<Packet>);
  double CalculateDelay(Ptr<Packet>, Vector*);
  //double RecoveryDelay(Ptr<Packet>, Vector*);
  void CalculatePosition(Ptr<Packet>);
  void SetMeasureTimer(Ptr<Packet>,double);
  bool IsTarget(Ptr<Packet>);
  bool IsCloseEnough(Ptr<Packet>);


  Ptr<Packet> CreatePacket();
  Ptr<Packet> PrepareMessage(unsigned int dtype, AquaSimAddress to_addr, int msg_type);


  void DataForSink(Ptr<Packet> pkt);
  void StopSource();
  void MACprepare(Ptr<Packet> pkt);
  void MACsend(Ptr<Packet> pkt, double delay=0);

  virtual void DoInitialize();
  virtual void DoDispose();
};  // class AquaSimVBF

}  // namespace ns3

#endif /* AQUA_SIM_ROUTING_VBF_H */
