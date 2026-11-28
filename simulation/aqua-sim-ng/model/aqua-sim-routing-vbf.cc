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

#include "aqua-sim-routing-vbf.h"
#undef NS_LOG_INFO
#define NS_LOG_INFO(msg) std::cout << msg << std::endl
#include "aqua-sim-header-routing.h"
#include "aqua-sim-header.h"
#include "aqua-sim-pt-tag.h"
#include "aqua-sim-propagation.h"

#include "ns3/log.h"
#include "ns3/integer.h"
#include "ns3/uinteger.h"
#include "ns3/boolean.h"
#include "ns3/double.h"
#include "ns3/string.h"
#include "ns3/mobility-model.h"
#include "ns3/simulator.h"
#include <fstream>

#include <algorithm>
#include <cmath>
#include <iomanip>

using namespace ns3;

NS_LOG_COMPONENT_DEFINE("AquaSimVBF");
NS_OBJECT_ENSURE_REGISTERED(VbfRouteTag);

VbfRouteTag::VbfRouteTag()
  : m_designatedNextHop(UNSET_ADDR),
    m_avoidedNeighbor(UNSET_ADDR),
    m_recoveryFlag(0),
    m_beaconFlag(0),
    m_senderPos(Vector()),
    m_senderEnergy(100.0),
    m_senderInitEnergy(100.0),
    m_senderTxRange(250.0),
    m_senderBestQ(0.0),
    m_visitedCount(0)
{
  for (uint8_t i = 0; i < MAX_VISITED; ++i)
  {
    m_visited[i] = UNSET_ADDR;
  }
}

TypeId
VbfRouteTag::GetTypeId(void)
{
  static TypeId tid = TypeId("ns3::VbfRouteTag")
    .SetParent<Tag>()
    .AddConstructor<VbfRouteTag>();
  return tid;
}

TypeId
VbfRouteTag::GetInstanceTypeId(void) const
{
  return GetTypeId();
}

uint32_t
VbfRouteTag::GetSerializedSize(void) const
{
  return 2 + 2 + 1 + 1 + (3 * 8) + (4 * 8) + 1 + (m_visitedCount * 2);
}

void
VbfRouteTag::Serialize(TagBuffer i) const
{
  i.WriteU16(m_designatedNextHop);
  i.WriteU16(m_avoidedNeighbor);
  i.WriteU8(m_recoveryFlag);
  i.WriteU8(m_beaconFlag);
  i.WriteDouble(m_senderPos.x);
  i.WriteDouble(m_senderPos.y);
  i.WriteDouble(m_senderPos.z);
  i.WriteDouble(m_senderEnergy);
  i.WriteDouble(m_senderInitEnergy);
  i.WriteDouble(m_senderTxRange);
  i.WriteDouble(m_senderBestQ);
  i.WriteU8(m_visitedCount);
  for (uint8_t idx = 0; idx < m_visitedCount; ++idx)
  {
    i.WriteU16(m_visited[idx]);
  }
}

void
VbfRouteTag::Deserialize(TagBuffer i)
{
  m_designatedNextHop = i.ReadU16();
  m_avoidedNeighbor = i.ReadU16();
  m_recoveryFlag = i.ReadU8();
  m_beaconFlag = i.ReadU8();
  m_senderPos.x = i.ReadDouble();
  m_senderPos.y = i.ReadDouble();
  m_senderPos.z = i.ReadDouble();
  m_senderEnergy = i.ReadDouble();
  m_senderInitEnergy = i.ReadDouble();
  m_senderTxRange = i.ReadDouble();
  m_senderBestQ = i.ReadDouble();
  m_visitedCount = i.ReadU8();
  if (m_visitedCount > MAX_VISITED)
  {
    m_visitedCount = MAX_VISITED;
  }
  for (uint8_t idx = 0; idx < m_visitedCount; ++idx)
  {
    m_visited[idx] = i.ReadU16();
  }
}

void
VbfRouteTag::Print(std::ostream &os) const
{
  os << "NextHop=" << m_designatedNextHop
     << " Recovery=" << static_cast<uint32_t>(m_recoveryFlag)
     << " Visited=" << static_cast<uint32_t>(m_visitedCount);
}

void
VbfRouteTag::AddVisited(uint16_t addr)
{
  if (addr == UNSET_ADDR || HasVisited(addr))
  {
    return;
  }
  if (m_visitedCount < MAX_VISITED)
  {
    m_visited[m_visitedCount++] = addr;
  }
}

bool
VbfRouteTag::HasVisited(uint16_t addr) const
{
  for (uint8_t idx = 0; idx < m_visitedCount; ++idx)
  {
    if (m_visited[idx] == addr)
    {
      return true;
    }
  }
  return false;
}
//NS_OBJECT_ENSURE_REGISTERED(AquaSimPktHashTable);

AquaSimPktHashTable::AquaSimPktHashTable() {
  NS_LOG_FUNCTION(this);
  m_windowSize=WINDOW_SIZE;
  //  lower_counter=0;
  // 50 items in the hash table, however, because it begins by 0, so, minus 1
  //Tcl_InitHashTable(&m_htable, 3);
}

AquaSimPktHashTable::~AquaSimPktHashTable()
{
  NS_LOG_FUNCTION(this);
  for (std::map<hash_entry,vbf_neighborhood*>::iterator it=m_htable.begin(); it!=m_htable.end(); ++it) {

    delete it->second;
  }
  m_htable.clear();
}

void
AquaSimPktHashTable::Reset()
{
  m_htable.clear();
  /*
	vbf_neighborhood *hashPtr;
	Tcl_HashEntry *entryPtr;
	Tcl_HashSearch searchPtr;

	entryPtr = Tcl_FirstHashEntry(&m_htable, &searchPtr);
	while (entryPtr != NULL) {
		hashPtr = (vbf_neighborhood *)Tcl_GetHashValue(entryPtr);
		delete hashPtr;
		Tcl_DeleteHashEntry(entryPtr);
		entryPtr = Tcl_NextHashEntry(&searchPtr);
	}
  */
}

vbf_neighborhood*
AquaSimPktHashTable::GetHash(AquaSimAddress senderAddr, unsigned int pk_num)
{
  hash_entry entry = std::make_pair (senderAddr,pk_num);
  std::map<hash_entry,vbf_neighborhood*>::iterator it;

  it = m_htable.find(entry);

  if (it == m_htable.end())
    return NULL;

  return it->second;
  /*
  unsigned int key[3];

	key[0] = senderAddr;
	key[1] = 0; //sender_id.port_;
	key[2] = pk_num;

	Tcl_HashEntry *entryPtr = Tcl_FindHashEntry(&m_htable, (char *)key);

	if (entryPtr == NULL )
		return NULL;

	return (vbf_neighborhood *)Tcl_GetHashValue(entryPtr);
  */
}

void
AquaSimPktHashTable::PutInHash(AquaSimAddress sAddr, unsigned int pkNum)
{
	//Tcl_HashEntry *entryPtr;
	// Pkt_Hash_Entry    *hashPtr;
	vbf_neighborhood* hashPtr;
  //unsigned int key[3];
	//bool newPtr = true;

	//key[1]=0; //(vbh->sender_id).port_;
  hash_entry entry = std::make_pair (sAddr,pkNum);
  std::map<hash_entry,vbf_neighborhood*>::iterator it;

	int k=pkNum-m_windowSize;
	if(k>0)    //TODO verify this in future work
	{
		for (int i=0; i<k; i++)
		{
      entry.second = i;
      it = m_htable.find(entry);
      if(it != m_htable.end())
      {
        hashPtr = it->second;
        delete hashPtr;
        m_htable.erase(it);
      }
		}
	}

  entry.second = pkNum;
  hashPtr = GetHash(sAddr,pkNum);
  //entryPtr = Tcl_CreateHashEntry(&m_htable, (char *)key, &newPtr);
	if (hashPtr != NULL) {
		int m=hashPtr->number;
		if (m<MAX_NEIGHBOR) {
			hashPtr->number++;
			hashPtr->neighbor[m].x=0;
			hashPtr->neighbor[m].y=0;
			hashPtr->neighbor[m].z=0;
		}
		return;
	}
	hashPtr=new vbf_neighborhood[1];
	hashPtr[0].number=1;
	hashPtr[0].neighbor[0].x=0;
	hashPtr[0].neighbor[0].y=0;
	hashPtr[0].neighbor[0].z=0;
  std::pair<hash_entry,vbf_neighborhood*> newPair;
  newPair.first=entry; newPair.second=hashPtr;
  if (m_htable.insert(newPair).second == false)
  {
    delete newPair.second;
  }
	//Tcl_SetHashValue(entryPtr, hashPtr);
}

void
AquaSimPktHashTable::PutInHash(AquaSimAddress sAddr, unsigned int pkNum, Vector p)
{
  NS_LOG_DEBUG("PutinHash begin:" << sAddr << "," << pkNum << ",(" << p.x << "," << p.y << "," << p.z << ")");
	//Tcl_HashEntry *entryPtr;
	// Pkt_Hash_Entry    *hashPtr;
	vbf_neighborhood* hashPtr;
	//unsigned int key[3];
	//bool newPtr = true;

	//key[1]=0; //(vbh->sender_id).port_;
  hash_entry entry = std::make_pair (sAddr,pkNum);
  std::map<hash_entry,vbf_neighborhood*>::iterator it;
	int k=pkNum-m_windowSize;
	if(k>0)
	{
		for (int i=0; i<k; i++)
		{
      entry.second = i;
      it = m_htable.find(entry);
      if(it != m_htable.end())
      {
        hashPtr = it->second;
        delete hashPtr;
        m_htable.erase(it);
      }
		}
	}

  entry.second = pkNum;
  hashPtr = GetHash(sAddr,pkNum);
  //entryPtr = Tcl_CreateHashEntry(&m_htable, (char *)key, &newPtr);
	if (hashPtr != NULL)
	{
		int m=hashPtr->number;
		// printf("hash_table: this is not old item, there are %d item inside\n",m);
		if (m<MAX_NEIGHBOR) {
			hashPtr->number++;
			hashPtr->neighbor[m].x=p.x;
			hashPtr->neighbor[m].y=p.y;
			hashPtr->neighbor[m].z=p.z;
		}
		return;
	}
	hashPtr=new vbf_neighborhood[1];
	hashPtr[0].number=1;
	hashPtr[0].neighbor[0].x=p.x;
	hashPtr[0].neighbor[0].y=p.y;
	hashPtr[0].neighbor[0].z=p.z;

  std::pair<hash_entry,vbf_neighborhood*> newPair;
  newPair.first=entry; newPair.second=hashPtr;
  if (m_htable.insert(newPair).second == false)
  {
    delete newPair.second;
  }
	//Tcl_SetHashValue(entryPtr, hashPtr);
}

AquaSimDataHashTable::AquaSimDataHashTable() {
  NS_LOG_FUNCTION(this);
  Reset();
  //Tcl_InitHashTable(&htable, MAX_ATTRIBUTE);
}

AquaSimDataHashTable::~AquaSimDataHashTable()
{
  NS_LOG_FUNCTION(this);
  Reset();
}

void
AquaSimDataHashTable::Reset()
{
  for (std::map<int*,int*>::iterator it=m_htable.begin(); it!=m_htable.end(); ++it) {
    delete it->first;
    delete it->second;
  }
  m_htable.clear();
  /*
	Tcl_HashEntry *entryPtr;
	Tcl_HashSearch searchPtr;

	entryPtr = Tcl_FirstHashEntry(&htable, &searchPtr);
	while (entryPtr != NULL) {
		Tcl_DeleteHashEntry(entryPtr);
		entryPtr = Tcl_NextHashEntry(&searchPtr);
	}
  */
}

int*
AquaSimDataHashTable::GetHash(int* attr)
{
  std::map<int*,int*>::iterator it;
  it = m_htable.find(attr);
  if (it == m_htable.end())
    return NULL;

  return it->second;
}

void
AquaSimDataHashTable::PutInHash(int* attr)
{
	//bool newPtr = true;

	//Tcl_HashEntry* entryPtr=Tcl_CreateHashEntry(&htable, (char *)attr, &newPtr);
	if (m_htable.count(attr)>0)
		return;

	int *hashPtr=new int[1];
	hashPtr[0]=1;
  m_htable.insert(std::pair<int*,int*>(attr,hashPtr));
	//Tcl_SetHashValue(entryPtr, hashPtr);
}

NS_OBJECT_ENSURE_REGISTERED(AquaSimVBF);

AquaSimVBF::AquaSimVBF()
{
	// Initialize variables.
	//  printf("VB initialized\n");
	m_pkCount = 0;
	m_width=0;
	m_counter=0;
	m_priority=1.5;
	//m_useOverhear = 0;
	m_enableRouting = 1;
  m_targetPos = Vector();
  m_rand = CreateObject<UniformRandomVariable> ();

// Q-learning hyper-parameters (kept simple for explanation):
//   alpha = 0.3  learning rate   (how fast new experience replaces old belief)
//   gamma = 0.9  discount factor (how much the neighbour's onward route matters)
//   eps   = 0.1  exploration     (10% of training decisions try another neighbour)
//   w     = 0.4  RL weight       (next-hop score = 60% heuristic rules + 40% learned Q)
m_learningRate = 0.3;
m_discountFactor = 0.9;
m_epsilon = 0.1;
m_enableContinuousLearning = true;
m_rlWeight = 0.4;
m_lastFeedbackBestQ = 0.0;
m_use16States = true;
m_qUpdatesCount = 0;
m_cumulativeReward = 0.0;
m_rewardEventsCount = 0;
m_fwdActionCount = 0;
m_defActionCount = 0;
m_avdActionCount = 0;
m_loadQTablePath = "";
m_saveQTablePath = "";
InitializeQTable();
m_ackTimeout = 5.0; // Configurable ACK timeout (seconds)

m_acksSentCount = 0;
m_acksRecvCount = 0;
m_ackTimeoutsCount = 0;
m_duplicateAcksCount = 0;
m_positiveRewardsCount = 0;
m_negativeRewardsCount = 0;
m_qUpdatesForwardCount = 0;
m_qUpdatesDeferCount = 0;
m_qUpdatesAvoidCount = 0;
m_recreatedExperiencesBlocked = 0;
m_consecutiveTimeouts = 0;

m_selfHealing = true;
m_enableRlSelection = true;
m_beaconInterval = 4.0;
m_neighborExpiry = 12.0;
m_faultThreshold = 2;
m_blacklistDuration = 30.0;
m_minResidualEnergy = 1.0;
m_startupGraceTime = 2.5;
m_recoveryBeaconThreshold = 3;
m_recoveryCommThreshold = 2;
m_dupCacheTtl = 60.0;
m_dupCacheMaxEntries = 512;
m_lastControlOrDataTxTime = -100.0;
m_recoverySuccessCount = 0;
m_recoveryFailuresCount = 0;
m_candidatesEvaluatedTotal = 0;
m_dupSuppressedCount = 0;
m_beaconsSentCount = 0;
m_beaconsDeferredCount = 0;
m_neighborRecoveryCount = 0;
}

void
AquaSimVBF::SetNetDevice(Ptr<AquaSimNetDevice> device)
{
  AquaSimRouting::SetNetDevice(device);
  if (m_selfHealing && device && !m_beaconEvent.IsRunning())
  {
    // Defer slot calculation until t=0.01s so Node ID and AquaSimAddress are both assigned
    m_beaconEvent = Simulator::Schedule(Seconds(0.01), &AquaSimVBF::ScheduleInitialBeacon, this);
  }
}

void
AquaSimVBF::ScheduleInitialBeacon()
{
  if (!m_selfHealing || !m_device)
  {
    return;
  }
  uint32_t slot = m_device->GetNode()
      ? m_device->GetNode()->GetId()
      : static_cast<uint32_t>(AquaSimAddress::ConvertFrom(m_device->GetAddress()).GetAsInt());

  int numStates = m_use16States ? 16 : 8;
  std::cout << "[Q-TABLE-INIT] Node=" << slot
            << " Mode=" << (m_enableContinuousLearning ? "CONTINUOUS" : "FROZEN")
            << " InitialQVal=0.0 StateCount=" << numStates
            << " CandStateCount=24"
            << " StateModel=" << (m_use16States ? "16_STATE_ENERGY_TIER" : "8_STATE_LEGACY")
            << " Alpha=" << m_learningRate
            << " Gamma=" << m_discountFactor
            << " Epsilon=" << m_epsilon
            << std::endl;

  double initialDelay = 0.02 + static_cast<double>(slot % 16) * 0.08
                      + (m_rand ? m_rand->GetValue(0.0, 0.012) : 0.0);
  m_beaconEvent = Simulator::Schedule(Seconds(initialDelay), &AquaSimVBF::SendNeighborBeacon, this);
}
// ==========================================
// Q-LEARNING IMPLEMENTATION
// ==========================================

int AquaSimVBF::GetRLState(double energy, double progress)
{
    int faultLevel = (m_consecutiveTimeouts >= 2) ? 1 : 0;
    int progressLevel = (progress <= 0.0) ? 0 : 1;

    if (m_use16States)
    {
        // Level 0: Energy > 75 J (High)
        // Level 1: Energy > 50 J and <= 75 J (Medium)
        // Level 2: Energy > 25 J and <= 50 J (Low)
        // Level 3: Energy <= 25 J (Critical)
        int energyLevel = (energy > 75.0) ? 0 :
                          (energy > 50.0) ? 1 :
                          (energy > 25.0) ? 2 : 3;

        return (faultLevel * 8) + (energyLevel * 2) + progressLevel;
    }
    else
    {
        int energyLevel = (energy < 30.0) ? 0 : 1;
        return (faultLevel * 4) + (energyLevel * 2) + progressLevel;
    }
}


int AquaSimVBF::SelectRLAction(int state)
{
    double randomValue = m_rand->GetValue(0.0, 1.0);

    // Epsilon-greedy exploration
    if (randomValue < m_epsilon)
    {
        int act = m_rand->GetInteger(0, 2);
        if (act == RL_FORWARD) m_fwdActionCount++;
        else if (act == RL_DEFER) m_defActionCount++;
        else if (act == RL_AVOID) m_avdActionCount++;
        return act;
    }

    int bestAction = RL_FORWARD;
    double bestValue = m_qTable[{state, RL_FORWARD}];

    for (int action = RL_DEFER; action <= RL_AVOID; action++)
    {
        double value = m_qTable[{state, action}];

        if (value > bestValue)
        {
            bestValue = value;
            bestAction = action;
        }
    }

    if (bestAction == RL_FORWARD) m_fwdActionCount++;
    else if (bestAction == RL_DEFER) m_defActionCount++;
    else if (bestAction == RL_AVOID) m_avdActionCount++;

    return bestAction;
}

void AquaSimVBF::InitializeQTable()
{
    int numStates = m_use16States ? 16 : 8;
    for (int s = 0; s < numStates; ++s)
    {
        m_qTable[{s, RL_FORWARD}] = 0.0;
        m_qTable[{s, RL_DEFER}] = 0.0;
        m_qTable[{s, RL_AVOID}] = 0.0;
    }
    for (int cs = 0; cs < 24; ++cs)
    {
        m_candStateQ[cs] = 0.0;
    }
}

void AquaSimVBF::RecordEnvironmentalReward(
    int state, int action, double reward, int nextState)
{
    // Environmental reward accumulation - active in BOTH Frozen and Continuous modes
    m_cumulativeReward += reward;
    m_rewardEventsCount++;
    m_stateVisits[state]++;

    int nodeId = (m_device && m_device->GetNode()) ? m_device->GetNode()->GetId() : 0;
    std::cout << "[ENV-REWARD] Time=" << Simulator::Now().GetSeconds()
              << " Node=" << nodeId
              << " State=" << state
              << " Action=" << action
              << " Reward=" << reward
              << " NextState=" << nextState
              << " CumReward=" << m_cumulativeReward
              << " TotalEvents=" << m_rewardEventsCount
              << " Mode=" << (m_enableContinuousLearning ? "CONTINUOUS" : "FROZEN")
              << std::endl;

    // Decoupled: Q-table updating only executes if continuous learning is enabled
    if (m_enableContinuousLearning)
    {
        UpdateQTable(state, action, reward, nextState);
    }
}

void AquaSimVBF::UpdateQTable(
    int state, int action, double reward, int nextState)
{
    if (!m_enableContinuousLearning)
    {
        return; // Mode A: Frozen Q-table performs ZERO updates
    }

    double currentQ = m_qTable[{state, action}];
    double maxNextQ = m_qTable[{nextState, RL_FORWARD}];

    for (int nextAction = RL_DEFER; nextAction <= RL_AVOID; nextAction++)
    {
        double value = m_qTable[{nextState, nextAction}];

        if (value > maxNextQ)
        {
            maxNextQ = value;
        }
    }

    double newQ = currentQ + m_learningRate *
        (reward + m_discountFactor * maxNextQ - currentQ);
    m_qTable[{state, action}] = newQ;
    m_qUpdatesCount++;

    int nodeId = (m_device && m_device->GetNode()) ? m_device->GetNode()->GetId() : 0;
    std::cout << "[Q-TABLE-UPDATE] Time=" << Simulator::Now().GetSeconds()
              << " Node=" << nodeId
              << " State=" << state
              << " Action=" << action
              << " Reward=" << reward
              << " NextState=" << nextState
              << " OldQ=" << currentQ
              << " NewQ=" << newQ
              << " DeltaQ=" << std::abs(newQ - currentQ)
              << " CumReward=" << m_cumulativeReward
              << " TotalUpdates=" << m_qUpdatesCount
              << std::endl;
}

void AquaSimVBF::ApplyAckFeedback(
    int currentNodeId,
    uint32_t packetId,
    AquaSimAddress responder,
    uint8_t status)
{
    auto experienceKey = std::make_pair(currentNodeId, packetId);
    auto experience = m_rlExperiences.find(experienceKey);
    if (experience == m_rlExperiences.end())
    {
        return;
    }

    // Valid intermediate or terminal ACK confirms downstream forwarding; reset failure counter
    m_consecutiveTimeouts = 0;

    int state = experience->second.state;
    int action = experience->second.action;
    double progress = experience->second.progress;
    AquaSimAddress intendedNextHop = experience->second.intendedNextHop;
    int candState = experience->second.candState;
    double transRange = m_device->GetPhy()->GetTransRange();

    if (m_selfHealing)
    {
        uint16_t respId = responder.GetAsInt();
        auto nbIt = m_neighborTable.find(respId);
        if (nbIt != m_neighborTable.end())
        {
            double now = Simulator::Now().GetSeconds();
            nbIt->second.ackSuccessCount++;
            nbIt->second.lastDataOrAckTime = now;
            nbIt->second.lastHeardTime = now;
            if (nbIt->second.healthState == NEIGHBOR_FAILED ||
                nbIt->second.healthState == NEIGHBOR_RECOVERING ||
                nbIt->second.isFailed)
            {
                nbIt->second.recoveryCommCount++;
                nbIt->second.healthState = NEIGHBOR_RECOVERING;
                if (nbIt->second.recoveryCommCount >= m_recoveryCommThreshold)
                {
                    nbIt->second.healthState = NEIGHBOR_HEALTHY;
                    nbIt->second.isFailed = false;
                    nbIt->second.consecutiveTimeouts = 0;
                    nbIt->second.blacklistedUntil = 0.0;
                    nbIt->second.recoveryBeaconCount = 0;
                    nbIt->second.recoveryCommCount = 0;
                    m_neighborRecoveryCount++;
                    std::cout << "[NEIGHBOR-RECOVERED] Time=" << now
                              << " Node=" << currentNodeId
                              << " Neighbor=" << respId
                              << " Reason=AckCommEvidence"
                              << std::endl;
                }
            }
            else
            {
                nbIt->second.healthState = NEIGHBOR_HEALTHY;
                nbIt->second.consecutiveTimeouts = 0;
                nbIt->second.isFailed = false;
                nbIt->second.blacklistedUntil = 0.0;
            }
            nbIt->second.linkQualityEWMA = 0.7 * nbIt->second.linkQualityEWMA + 0.3 * 1.0;
        }
    }

    // Requirement 2 & 4: Distinguish terminal sink delivery vs. bounded 1-hop progress ACK
    double reward = 0.0;
    if (status == 2)
    {
        reward = 20.0;
    }
    else if (status == 1)
    {
        double normProgress = 0.0;
        if (transRange > 0.0)
        {
            normProgress = progress / transRange;
            if (normProgress < 0.0) normProgress = 0.0;
            if (normProgress > 1.0) normProgress = 1.0;
        }
        reward = 5.0 + 5.0 * normProgress;
    }
    else
    {
        reward = -5.0;
    }

    int nextState = state;
    RecordEnvironmentalReward(state, action, reward, nextState);

    if (m_selfHealing && intendedNextHop != AquaSimAddress::GetBroadcast())
    {
        uint16_t nhId = intendedNextHop.GetAsInt();
        double oldCandQ = m_candStateQ[candState];
        double oldNbQ = m_neighborQ[nhId];
        if (m_enableContinuousLearning)
        {
            double newCandQ = oldCandQ + m_learningRate * (reward + m_discountFactor * oldCandQ - oldCandQ);
            m_candStateQ[candState] = newCandQ;
            // Per-neighbour Q-learning (Q-routing):
            //   Q(me -> nb) <- Q + alpha * [ reward + gamma * bestQ(nb) - Q ]
            // bestQ(nb) = value of the neighbour's own best onward route, carried in its ACK.
            // The sink has no onward route, so its delivery ACK uses bestQ = 0.
            double onwardQ = (status == 2) ? 0.0 : m_lastFeedbackBestQ;
            double newNbQ = oldNbQ + m_learningRate * (reward + m_discountFactor * onwardQ - oldNbQ);
            m_neighborQ[nhId] = newNbQ;
            std::cout << "[NBQ-UPDATE] Time=" << Simulator::Now().GetSeconds()
                      << " Node=" << currentNodeId
                      << " Neighbor=" << nhId
                      << " Event=" << (status == 2 ? "SINK_DELIVERED" : "ACK")
                      << " Reward=" << reward
                      << " OnwardBestQ=" << onwardQ
                      << " OldQ=" << oldNbQ
                      << " NewQ=" << newNbQ
                      << std::endl;
            std::cout << "[CAND-Q-UPDATE] Time=" << Simulator::Now().GetSeconds()
                      << " Node=" << currentNodeId
                      << " CandState=" << candState
                      << " OldQ=" << oldCandQ
                      << " NewQ=" << newCandQ
                      << " Neighbor=" << nhId
                      << " OldNbQ=" << oldNbQ
                      << " NewNbQ=" << newNbQ
                      << " Reward=" << reward
                      << std::endl;
        }
    }

    if (reward > 0.0) m_positiveRewardsCount++;
    else m_negativeRewardsCount++;

    if (action == RL_FORWARD) m_qUpdatesForwardCount++;
    else if (action == RL_DEFER) m_qUpdatesDeferCount++;

    double updatedQ = m_qTable[std::make_pair(state, action)];

    std::cout << "RL Learning Update: Node="
        << currentNodeId
        << " Packet=" << packetId
        << " Action=" << action
        << " Status=" << static_cast<uint32_t>(status)
        << " Reward=" << reward
        << " New Q-value=" << updatedQ
        << std::endl;

    m_completedExperiences[experienceKey] = Simulator::Now();
    experience->second.savedPkt = 0;

    auto evIt = m_ackTimeoutEvents.find(experienceKey);
    if (evIt != m_ackTimeoutEvents.end())
    {
        evIt->second.Cancel();
        m_ackTimeoutEvents.erase(evIt);
    }

    m_rlExperiences.erase(experience);
}

void AquaSimVBF::ProcessRLFeedback(Ptr<Packet> packet)
{
    AquaSimHeader ash;
    RLFeedbackHeader feedback;

    packet->RemoveHeader(ash);
    packet->RemoveHeader(feedback);

    int currentNodeId = AquaSimAddress::ConvertFrom(
        GetNetDevice()->GetAddress()).GetAsInt();

    int forwarderId = feedback.GetForwarder().GetAsInt();
    uint32_t packetId = feedback.GetPacketId();
    uint8_t status = feedback.GetStatus();

    std::cout << "DEBUG FEEDBACK: CurrentNode="
              << currentNodeId
              << " Forwarder=" << forwarderId
              << " Packet=" << packetId
              << " Status=" << static_cast<uint32_t>(status)
              << std::endl;

    if (currentNodeId != forwarderId)
    {
        return;
    }

    m_acksRecvCount++;

    auto experienceKey = std::make_pair(currentNodeId, packetId);
    if (m_rlExperiences.find(experienceKey) == m_rlExperiences.end())
    {
        m_duplicateAcksCount++;
        std::cout << "DEBUG: Duplicate or late ACK ignored. Node="
                  << currentNodeId
                  << " Packet=" << packetId
                  << std::endl;
        return;
    }

    AquaSimAddress responder = feedback.GetReceiver();
    m_lastFeedbackBestQ = 0.0;
    if (m_selfHealing)
    {
        VbfRouteTag fbTag;
        if (packet->PeekPacketTag(fbTag))
        {
            m_lastFeedbackBestQ = fbTag.GetSenderBestQ();
            UpdateNeighborObservation(
                responder,
                fbTag.GetSenderPos(),
                fbTag.GetSenderEnergy(),
                fbTag.GetSenderInitEnergy(),
                fbTag.GetSenderTxRange(),
                OBS_ACK);
        }
    }

    ApplyAckFeedback(currentNodeId, packetId, responder, status);
}

void AquaSimVBF::AckTimeout(int nodeId, uint32_t packetId)
{
    auto experienceKey = std::make_pair(nodeId, packetId);
    auto experience = m_rlExperiences.find(experienceKey);

    // If experience was already acknowledged and erased, nothing to do
    if (experience == m_rlExperiences.end())
    {
        return;
    }

    // Active unacknowledged experience timed out: increment consecutive failure counter
    m_consecutiveTimeouts++;

    int state = experience->second.state;
    int action = experience->second.action;
    double expEnergy = experience->second.energy;
    double expProgress = experience->second.progress;
    AquaSimAddress intendedNextHop = experience->second.intendedNextHop;
    Ptr<Packet> savedPkt = experience->second.savedPkt;
    uint8_t retryCount = experience->second.retryCount;
    double expSentTime = experience->second.sentTime;

    // Requirement 1: Apply negative reward for unacknowledged transmission timeout.
    // A lost packet is worse than any successful hop (+5..+20), so it costs -20.
    double reward = m_selfHealing ? -20.0 : -5.0;
    int nextState = m_selfHealing ? GetRLState(expEnergy, expProgress) : state;

    RecordEnvironmentalReward(state, action, reward, nextState);

    m_ackTimeoutsCount++;
    m_negativeRewardsCount++;
    if (m_enableContinuousLearning)
    {
        if (action == RL_FORWARD) m_qUpdatesForwardCount++;
        else if (action == RL_DEFER) m_qUpdatesDeferCount++;
    }

    std::cout << "RL ACK Timeout: Node="
        << nodeId
        << " Packet=" << packetId
        << " Action=" << action
        << " Penalty=" << reward
        << " ConsecutiveTimeouts=" << m_consecutiveTimeouts
        << " New Q-value=" << m_qTable[{state, action}]
        << std::endl;

    bool triggerRecovery = false;
    if (m_selfHealing && intendedNextHop != AquaSimAddress::GetBroadcast())
    {
        double now = Simulator::Now().GetSeconds();
        uint16_t nhId = intendedNextHop.GetAsInt();
        bool isNewNb = (m_neighborTable.find(nhId) == m_neighborTable.end());
        auto &nb = m_neighborTable[nhId];
        if (isNewNb)
        {
            nb.addr = intendedNextHop;
            nb.linkQualityEWMA = 0.85;
            nb.ackSuccessCount = 0;
            nb.ackTimeoutCount = 0;
            nb.consecutiveTimeouts = 0;
            nb.isFailed = false;
            nb.blacklistedUntil = 0.0;
            nb.healthState = NEIGHBOR_HEALTHY;
            nb.recoveryBeaconCount = 0;
            nb.recoveryCommCount = 0;
            nb.lastBeaconCountedTime = -100.0;
            nb.lastDataOrAckTime = -100.0;
            nb.lastHeardTime = now;
        }
        nb.addr = intendedNextHop;
        nb.ackTimeoutCount++;

        // Penalize only the specific non-responding neighbor (do not smear innocent neighbors sharing candState)
        double oldNbQ = m_neighborQ[nhId];
        if (m_enableContinuousLearning)
        {
            // No ACK => packet did not move on, so there is no onward value: target = reward
            double newNbQ = oldNbQ + m_learningRate * (reward - oldNbQ);
            m_neighborQ[nhId] = newNbQ;
            std::cout << "[NBQ-UPDATE] Time=" << Simulator::Now().GetSeconds()
                      << " Node=" << nodeId
                      << " Neighbor=" << nhId
                      << " Event=TIMEOUT"
                      << " Reward=" << reward
                      << " OnwardBestQ=0"
                      << " OldQ=" << oldNbQ
                      << " NewQ=" << newNbQ
                      << std::endl;
            std::cout << "[CAND-Q-UPDATE] Time=" << Simulator::Now().GetSeconds()
                      << " Node=" << nodeId
                      << " CandState=-1"
                      << " OldQ=0"
                      << " NewQ=0"
                      << " Neighbor=" << nhId
                      << " OldNbQ=" << oldNbQ
                      << " NewNbQ=" << newNbQ
                      << " Reward=" << reward
                      << std::endl;
        }

        // Distinguish live MAC congestion from node death: if we observed real forwarding or ACK from nhId
        // AFTER this packet was sent, nhId is alive and the loss is transient congestion rather than node failure.
        bool observedAliveAfterSend = (nb.lastDataOrAckTime > expSentTime);
        if (now < m_startupGraceTime || observedAliveAfterSend)
        {
            nb.linkQualityEWMA = 0.85 * nb.linkQualityEWMA;
            if (now < m_startupGraceTime)
            {
                // Do not declare permanent failure while initial beacon discovery is stabilizing
                m_consecutiveTimeouts = 0;
            }
        }
        else
        {
            nb.consecutiveTimeouts++;
            nb.recoveryBeaconCount = 0;
            nb.recoveryCommCount = 0;
            nb.linkQualityEWMA = 0.7 * nb.linkQualityEWMA;

            if (nb.consecutiveTimeouts >= m_faultThreshold)
            {
                nb.isFailed = true;
                nb.healthState = NEIGHBOR_FAILED;
                nb.blacklistedUntil = now + m_blacklistDuration;
                std::cout << "[RL-FAULT-DETECT] Time=" << now
                          << " Node=" << nodeId
                          << " FailedNeighbor=" << nhId
                          << " ConsecutiveTimeouts=" << nb.consecutiveTimeouts
                          << " LinkQuality=" << nb.linkQualityEWMA
                          << std::endl;
            }
            else if (nb.healthState == NEIGHBOR_HEALTHY)
            {
                nb.healthState = NEIGHBOR_SUSPECT;
            }
        }
        triggerRecovery = (savedPkt != nullptr && retryCount < 1);
    }

    // Mark experience as completed (or erase before recovery retry)
    if (!triggerRecovery)
    {
        m_completedExperiences[experienceKey] = Simulator::Now();
    }
    m_ackTimeoutEvents.erase(experienceKey);

    // Erase experience to clean up memory and prevent double updates
    m_rlExperiences.erase(experience);

    if (triggerRecovery)
    {
        AttemptLocalRecovery(savedPkt, nodeId, packetId, intendedNextHop, retryCount + 1);
    }
}

void AquaSimVBF::CleanupCompletedExperiences()
{
    Time now = Simulator::Now();
    Time maxAge = Seconds(30.0);
    for (auto it = m_completedExperiences.begin(); it != m_completedExperiences.end(); )
    {
        if (now - it->second > maxAge)
        {
            it = m_completedExperiences.erase(it);
        }
        else
        {
            ++it;
        }
    }
}

void AquaSimVBF::SendRLFeedback(
    AquaSimAddress forwarder,
    uint32_t packetId,
    uint8_t status)
{
    // In legacy mode, source node 12 had no forwarding Q-table; in self-healing mode any forwarder receives feedback.
    if (forwarder == AquaSimAddress::GetBroadcast() || (!m_selfHealing && forwarder.GetAsInt() == 12))
    {
        return;
    }

    Ptr<Packet> feedbackPacket = Create<Packet>();

    RLFeedbackHeader feedback;
    feedback.SetForwarder(forwarder);
    feedback.SetPacketId(packetId);

    AquaSimAddress currentNode =
        AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress());

    feedback.SetReceiver(currentNode);
    feedback.SetStatus(status);

    feedbackPacket->AddHeader(feedback);

    // Add Aqua-Sim header configured for unicast to the forwarder
    AquaSimHeader ash;
    ash.SetDirection(AquaSimHeader::DOWN);
    ash.SetNumForwards(1);
    ash.SetSAddr(currentNode);
    ash.SetDAddr(forwarder);
    ash.SetNextHop(forwarder);
    ash.SetTimeStamp(Simulator::Now());
    ash.SetSize(feedbackPacket->GetSize());

    feedbackPacket->AddHeader(ash);

    AquaSimPtTag ptag;
    ptag.SetPacketType(AquaSimPtTag::PT_RL_FEEDBACK);
    feedbackPacket->AddPacketTag(ptag);

    if (m_selfHealing)
    {
        VbfRouteTag fbTag;
        fbTag.SetSenderPos(GetNetDevice()->GetPosition());
        if (GetNetDevice()->EnergyModel())
        {
            fbTag.SetSenderEnergy(GetNetDevice()->EnergyModel()->GetEnergy());
            fbTag.SetSenderInitEnergy(GetNetDevice()->EnergyModel()->GetInitialEnergy());
        }
        if (GetNetDevice()->GetPhy())
        {
            fbTag.SetSenderTxRange(GetNetDevice()->GetPhy()->GetTransRange());
        }
        fbTag.SetSenderBestQ(status == 2 ? 0.0 : GetBestNeighborQ());
        feedbackPacket->AddPacketTag(fbTag);
    }

    SendDown(
        feedbackPacket,
        forwarder,
        Seconds(0));

    m_acksSentCount++;

    std::cout << "RL Feedback Sent: Forwarder="
              << forwarder.GetAsInt()
              << " Receiver=" << currentNode.GetAsInt()
              << " Packet=" << packetId
              << " Status=" << static_cast<uint32_t>(status)
              << std::endl;
}

TypeId
AquaSimVBF::GetTypeId(void)
{
  static TypeId tid = TypeId ("ns3::AquaSimVBF")
    .SetParent<AquaSimRouting> ()
    .AddConstructor<AquaSimVBF> ()
    .AddAttribute ("HopByHop", "Hop by hop VBF setting. Default 0 is false.",
      IntegerValue(0),
      MakeIntegerAccessor(&AquaSimVBF::m_hopByHop),
      MakeIntegerChecker<int>())
    .AddAttribute ("EnableRouting", "Enable routing VBF setting. Default 1 is true.",
      IntegerValue(1),
      MakeIntegerAccessor(&AquaSimVBF::m_enableRouting),
      MakeIntegerChecker<int>())
    .AddAttribute ("Width", "Width of VBF. Default is 100.",
      DoubleValue(100),
      MakeDoubleAccessor(&AquaSimVBF::m_width),
      MakeDoubleChecker<double>())
    .AddAttribute ("TargetPos", "Position of target sink (x,y,z).",
      Vector3DValue(),
      MakeVector3DAccessor(&AquaSimVBF::m_targetPos),
      MakeVector3DChecker())
    .AddAttribute ("AckTimeout", "ACK timeout in seconds for RL experiences. Default is 5.0.",
      DoubleValue(5.0),
      MakeDoubleAccessor(&AquaSimVBF::m_ackTimeout),
      MakeDoubleChecker<double>())
    .AddAttribute ("SelfHealing", "Enable multi-candidate RL self-healing alternative forwarding.",
      BooleanValue(true),
      MakeBooleanAccessor(&AquaSimVBF::m_selfHealing),
      MakeBooleanChecker())
    .AddAttribute ("EnableRLSelection", "Enable RL Q-value bonus and epsilon exploration in candidate selection.",
      BooleanValue(true),
      MakeBooleanAccessor(&AquaSimVBF::m_enableRlSelection),
      MakeBooleanChecker())
    .AddAttribute ("RLWeight", "Share of the learned Q-value in next-hop selection: score = (1-w)*heuristic + w*Q (default 0.4).",
      DoubleValue(0.4),
      MakeDoubleAccessor(&AquaSimVBF::m_rlWeight),
      MakeDoubleChecker<double>(0.0, 1.0))
    .AddAttribute ("Use16StateModel", "Use 16-state multi-tier energy model (true) or legacy 8-state model (false).",
      BooleanValue(true),
      MakeBooleanAccessor(&AquaSimVBF::m_use16States),
      MakeBooleanChecker())
    .AddAttribute ("EnableContinuousLearning", "Enable continuous Q-table updates during simulation (true) or freeze Q-table (false).",
      BooleanValue(true),
      MakeBooleanAccessor(&AquaSimVBF::m_enableContinuousLearning),
      MakeBooleanChecker())
    .AddAttribute ("LoadQTablePath", "File path to load initial Q-table.",
      StringValue(""),
      MakeStringAccessor(&AquaSimVBF::m_loadQTablePath),
      MakeStringChecker())
    .AddAttribute ("SaveQTablePath", "File path to save Q-table on teardown.",
      StringValue(""),
      MakeStringAccessor(&AquaSimVBF::m_saveQTablePath),
      MakeStringChecker())
    .AddAttribute ("BeaconInterval", "Periodic neighbor discovery beacon interval in seconds.",
      DoubleValue(4.0),
      MakeDoubleAccessor(&AquaSimVBF::m_beaconInterval),
      MakeDoubleChecker<double>())
    .AddAttribute ("NeighborExpiry", "Time in seconds before silent neighbor entry expires.",
      DoubleValue(12.0),
      MakeDoubleAccessor(&AquaSimVBF::m_neighborExpiry),
      MakeDoubleChecker<double>())
    .AddAttribute ("FaultThreshold", "Consecutive ACK timeouts before marking neighbor failed.",
      UintegerValue(2),
      MakeUintegerAccessor(&AquaSimVBF::m_faultThreshold),
      MakeUintegerChecker<uint32_t>())
    .AddAttribute ("BlacklistDuration", "Duration in seconds to exclude a failed neighbor unless recovery verified.",
      DoubleValue(30.0),
      MakeDoubleAccessor(&AquaSimVBF::m_blacklistDuration),
      MakeDoubleChecker<double>())
    .AddAttribute ("MinResidualEnergy", "Minimum residual energy (J) for an eligible forwarding neighbor.",
      DoubleValue(1.0),
      MakeDoubleAccessor(&AquaSimVBF::m_minResidualEnergy),
      MakeDoubleChecker<double>())
    .AddAttribute ("StartupGraceTime", "Initial beacon warmup time (s) before timeout fault blacklisting.",
      DoubleValue(2.5),
      MakeDoubleAccessor(&AquaSimVBF::m_startupGraceTime),
      MakeDoubleChecker<double>())
    .AddAttribute ("RecoveryBeaconThreshold", "Consecutive post-blacklist beacons required to verify recovered neighbor.",
      UintegerValue(3),
      MakeUintegerAccessor(&AquaSimVBF::m_recoveryBeaconThreshold),
      MakeUintegerChecker<uint32_t>())
    .AddAttribute ("RecoveryCommThreshold", "Consecutive real forwarding/ACK observations required to verify recovered neighbor.",
      UintegerValue(2),
      MakeUintegerAccessor(&AquaSimVBF::m_recoveryCommThreshold),
      MakeUintegerChecker<uint32_t>())
    .AddAttribute ("DuplicateCacheTtl", "Packet lifetime (s) for self-healing duplicate suppression cache.",
      DoubleValue(60.0),
      MakeDoubleAccessor(&AquaSimVBF::m_dupCacheTtl),
      MakeDoubleChecker<double>())
    .AddAttribute ("DuplicateCacheMaxEntries", "Maximum entries per node in self-healing duplicate cache.",
      UintegerValue(512),
      MakeUintegerAccessor(&AquaSimVBF::m_dupCacheMaxEntries),
      MakeUintegerChecker<uint32_t>())
  ;
  return tid;
  //bind("m_useOverhear_", &m_useOverhear);
}

int64_t
AquaSimVBF::AssignStreams (int64_t stream)
{
  NS_LOG_FUNCTION (this << stream);
  m_rand->SetStream(stream);
  return 1;
}

bool
AquaSimVBF::Recv(Ptr<Packet> packet, const Address &dest, uint16_t protocolNumber)
{
  NS_LOG_FUNCTION(this);
  AquaSimHeader ash;
  VBHeader vbh;
  AquaSimPtTag ptag;
  
// DEBUG: Read the actual incoming AquaSimHeader
if (packet->PeekHeader(ash))
{
    std::cout << "DEBUG INCOMING ASH: NumForwards="
              << ash.GetNumForwards()
              << " UID=" << ash.GetUId()
              << " Source=" << ash.GetSAddr()
              << std::endl;
}


  // Check for RL feedback before normal VBF processing
  if (packet->PeekPacketTag(ptag) &&
      ptag.GetPacketType() == AquaSimPtTag::PT_RL_FEEDBACK)
  {
      NS_LOG_INFO("RL Feedback packet received");
      ProcessRLFeedback(packet);
      return true;
  }

  VbfRouteTag beaconCheckTag;
  if (m_selfHealing && packet->PeekPacketTag(beaconCheckTag) && beaconCheckTag.IsBeacon())
  {
      ProcessNeighborBeacon(packet, beaconCheckTag);
      return true;
  }

  // Continue normal VBF processing
std::cout << "\nDEBUG: VBF Recv entered"
          << " Packet UID=" << packet->GetUid()
          << " Size=" << packet->GetSize()
          << std::endl;

AquaSimPtTag debugTag;

if (packet->PeekPacketTag(debugTag))
{
    std::cout << "DEBUG: Packet Type="
              << debugTag.GetPacketType()
              << std::endl;
}
else
{
    std::cout << "DEBUG: No packet tag found"
              << std::endl;
}
  if (ash.GetNumForwards() <= 0) {  //no headers //TODO create specalized Application instead of using this hack.
    // P0 FIX: Remove the temporary AquaSimHeader added by NetDevice before adding VBHeader
    packet->RemoveHeader(ash);

    ash.SetDirection(AquaSimHeader::DOWN);
    ash.SetNumForwards(1);
    ash.SetSAddr(AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()));
    ash.SetDAddr(AquaSimAddress::ConvertFrom(dest));
    ash.SetTimeStamp(Simulator::Now());

    // Yiqian Xia(xiayiqian71@zju.edu.cn) added to set unique pkt id. -2019/1/10
	ash.SetUId (packet->GetUid());

    vbh.SetMessType(AS_DATA);
    vbh.SetSenderAddr(AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()));
    vbh.SetForwardAddr(AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()));
    vbh.SetTargetAddr(AquaSimAddress::ConvertFrom(dest));
    vbh.SetPkNum(packet->GetUid());

    Ptr<Object> sObject = GetNetDevice()->GetNode();
    Ptr<MobilityModel> sModel = sObject->GetObject<MobilityModel> ();
    vbh.SetOriginalSource(sModel->GetPosition());
    vbh.SetExtraInfo_f(sModel->GetPosition());
    vbh.SetExtraInfo_t(m_targetPos);
    vbh.SetExtraInfo_o(sModel->GetPosition());

    if (m_selfHealing)
    {
      VbfRouteTag initTag;
      if (packet->PeekPacketTag(initTag)) packet->RemovePacketTag(initTag);
      initTag.SetBeaconFlag(0);
      initTag.SetDesignatedNextHop(VbfRouteTag::UNSET_ADDR);
      initTag.SetAvoidedNeighbor(VbfRouteTag::UNSET_ADDR);
      initTag.SetRecoveryFlag(0);
      initTag.SetSenderPos(sModel->GetPosition());
      if (GetNetDevice()->EnergyModel())
      {
        initTag.SetSenderEnergy(GetNetDevice()->EnergyModel()->GetEnergy());
        initTag.SetSenderInitEnergy(GetNetDevice()->EnergyModel()->GetInitialEnergy());
      }
      if (GetNetDevice()->GetPhy())
      {
        initTag.SetSenderTxRange(GetNetDevice()->GetPhy()->GetTransRange());
      }
      initTag.AddVisited(AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()).GetAsInt());
      packet->AddPacketTag(initTag);
    }

    packet->AddHeader(vbh);
  } else {
    // P0 FIX: Temporarily remove AquaSimHeader before reading VBHeader
    packet->RemoveHeader(ash);
    packet->PeekHeader(vbh);
    //ignoring forward iterator, but this can be simply changed if necessary

      // DEBUG: Compare AquaSimHeader UID and VBHeader packet ID
      std::cout << "DEBUG HEADER COMPARE: ASH_UID="
                << ash.GetUId()
                << " VB_PACKET_ID=" << vbh.GetPkNum()
                << " Sender=" << vbh.GetSenderAddr()
                << " Forwarder=" << vbh.GetForwardAddr()
                << std::endl;

    if (m_selfHealing)
    {
      VbfRouteTag rxTag;
      if (packet->PeekPacketTag(rxTag))
      {
        UpdateNeighborObservation(
            vbh.GetForwardAddr(),
            vbh.GetExtraInfo().f,
            rxTag.GetSenderEnergy(),
            rxTag.GetSenderInitEnergy(),
            rxTag.GetSenderTxRange(),
            OBS_DATA_FWD);

        uint16_t myAddrId = AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()).GetAsInt();
        auto expIt = m_rlExperiences.find(std::make_pair(static_cast<int>(myAddrId), vbh.GetPkNum()));
        if (expIt != m_rlExperiences.end() && expIt->second.intendedNextHop == vbh.GetForwardAddr())
        {
          // Implicit passive ACK: overheard intended next hop forwarding this exact packet onward
          m_lastFeedbackBestQ = rxTag.GetSenderBestQ();
          ApplyAckFeedback(static_cast<int>(myAddrId), vbh.GetPkNum(), vbh.GetForwardAddr(), 1);
        }

        if (GetNetDevice()->GetAddress() != vbh.GetTargetAddr() &&
            rxTag.GetDesignatedNextHop() != VbfRouteTag::UNSET_ADDR &&
            rxTag.GetDesignatedNextHop() != myAddrId)
        {
          // Overheard packet intended for a different relay: do not poison PktTable/dupCache or steal forward
          packet = 0;
          return false;
        }
      }
    }
}
  std::string msg;
  if(ash.GetDirection () == AquaSimHeader::DOWN)
    {
      msg = ") transmitting packet: ";
    }
  else
    {
      msg = ") receiving packet: ";
    }

  NS_LOG_INFO("Me(" << AquaSimAddress::ConvertFrom(m_device->GetAddress()).GetAsInt() << msg
              << ash.GetSize() << " bytes ; "
              << ash.GetTxTime().GetSeconds() << " sec. ; Dest: "
              << ash.GetDAddr().GetAsInt()
              << " ; Src: " << ash.GetSAddr().GetAsInt()
              << " ; Forwards: " << ash.GetNumForwards()
              << " ; "
               );
  packet->AddHeader(ash);

	//unsigned char msg_type =vbh.GetMessType();  //unused
	//unsigned int dtype = vbh.GetDataType();  //unused
	//double t1=vbh.GetTs();  //unused

	if( !m_enableRouting ) {
		if( vbh.GetMessType() != AS_DATA ) {
			packet=0;
			return false;
		}

		if( vbh.GetSenderAddr() == GetNetDevice()->GetAddress() ) {
      //packet->RemovePacketTag(ptag);
      ptag.SetPacketType(AquaSimPtTag::PT_UWVB);
      packet->ReplacePacketTag(ptag);
			MACprepare(packet);
			MACsend(packet, (m_rand->GetValue()*JITTER));
		}
		else if( vbh.GetTargetAddr() == GetNetDevice()->GetAddress() )  {
			DataForSink(packet);
		}
		return true;
	}

	if (m_selfHealing) {
		bool isDup = CheckAndRecordSeenData(vbh.GetSenderAddr(), vbh.GetPkNum());
		if (isDup) {
			m_dupSuppressedCount++;
			AquaSimAddress myAddr = AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress());
			if (myAddr == vbh.GetTargetAddr())
			{
				SendRLFeedback(vbh.GetForwardAddr(), vbh.GetPkNum(), 2);
			}
			else if (myAddr != vbh.GetForwardAddr())
			{
				VbfRouteTag dupTag;
				if (packet->PeekPacketTag(dupTag) && dupTag.GetDesignatedNextHop() == myAddr.GetAsInt())
				{
					SendRLFeedback(vbh.GetForwardAddr(), vbh.GetPkNum(), 1);
				}
			}
			std::cout << "[DUP-SUPPRESS] Time=" << Simulator::Now().GetSeconds()
			          << " Node=" << myAddr.GetAsInt()
			          << " Sender=" << vbh.GetSenderAddr().GetAsInt()
			          << " Packet=" << vbh.GetPkNum()
			          << " IsSink=" << (myAddr == vbh.GetTargetAddr() ? 1 : 0)
			          << std::endl;
			packet=0;
			return false;
		}
	}

	vbf_neighborhood *hashPtr= PktTable.GetHash(vbh.GetSenderAddr(), vbh.GetPkNum());
	// Received this packet before ?

	if (hashPtr != NULL) {
		PktTable.PutInHash(vbh.GetSenderAddr(), vbh.GetPkNum(),vbh.GetExtraInfo().f);
		if (m_selfHealing && GetNetDevice()->GetAddress() == vbh.GetTargetAddr())
		{
			SendRLFeedback(vbh.GetForwardAddr(), vbh.GetPkNum(), 2);
		}
		packet=0;
    return false;
		// printf("vectrobasedforward: this is duplicate packet\n");
	}
	else {
		// Never receive it before ? Put in hash table.
		//printf("vectrobasedforward: this is new packet\n");
		PktTable.PutInHash(vbh.GetSenderAddr(), vbh.GetPkNum(),vbh.GetExtraInfo().f);

    Ptr<Object> sObject = GetNetDevice()->GetNode();
    Ptr<MobilityModel> sModel = sObject->GetObject<MobilityModel> ();
    Vector forwarder = vbh.GetExtraInfo().f;

    packet->RemoveHeader(ash);
    packet->RemoveHeader(vbh);
    Vector d = Vector(sModel->GetPosition().x - forwarder.x,
                      sModel->GetPosition().y - forwarder.y,
                      sModel->GetPosition().z - forwarder.z);
    vbh.SetExtraInfo_d(d);
    packet->AddHeader(vbh);
    packet->AddHeader(ash);

// DEBUG: Check original sender and previous forwarder
std::cout << "DEBUG RECV HEADER: Node="
          << GetNetDevice()->GetAddress()
          << " OriginalSender=" << vbh.GetSenderAddr()
          << " PreviousForwarder=" << vbh.GetForwardAddr()
          << " Packet=" << vbh.GetPkNum()
          << std::endl;

ConsiderNew(packet);
	}

  return true;
}

void
AquaSimVBF::ConsiderNew(Ptr<Packet> pkt)
{
  NS_LOG_FUNCTION(this);
  AquaSimHeader ash;
  VBHeader vbh;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);
	unsigned char msg_type =vbh.GetMessType();
	//unsigned int dtype = vbh.GetDataType();  //unused
	double l;//,h;  //unused

	//Pkt_Hash_Entry *hashPtr;
	vbf_neighborhood *hashPtr;
	//  Agent_List *agentPtr;
	// PrvCurPtr  RetVal;
	AquaSimAddress from_nodeAddr;//, forward_nodeAddr;

	Ptr<Packet> gen_pkt;
	VBHeader gen_vbh;

	//  printf("Vectorbasedforward:oops!\n");
	switch (msg_type) {
	case INTEREST:
		// printf("Vectorbasedforward:it is interest packet!\n");
		hashPtr = PktTable.GetHash(vbh.GetSenderAddr(), vbh.GetPkNum());
    NS_LOG_INFO("ConsiderNew: INTEREST, hashptr #=" << hashPtr->number);
		// Check if it comes from sink agent of this node
		// If so we have to keep it in sink list

		from_nodeAddr = vbh.GetSenderAddr();
		//forward_nodeAddr = vbh.GetForwardAddr();
		//  printf("Vectorbasedforward:it the from_nodeaddr is %d %d  and theb this node id is %d ,%d!\n", from_nodeAddr,from_nodeID.port_,THIS_NODE.addr_,THIS_NODE.port_ );

		if (GetNetDevice()->GetAddress() == from_nodeAddr) {

			MACprepare(pkt);
			MACsend(pkt,m_rand->GetValue()*JITTER);
			//  printf("vectorbasedforward: after MACprepare(pkt)\n");
		}
		else
		{
			//CalculatePosition(pkt); not necessary with mobilitymodel
			//printf("vectorbasedforward: This packet is from different node\n");
			if (IsTarget(pkt))
			{
				// If this node is target?
				l=Advance(pkt);

				//    if (!SendUp(p))
      	//	     NS_LOG_WARN("DataForSink: Something went wrong when passing packet up to dmux.");
				//  printf("vectorbasedforward:%d send out the source-discovery \n",here_.addr_);
        pkt->RemoveHeader(ash);
        pkt->RemoveHeader(vbh);
        vbh.SetMessType(SOURCE_DISCOVERY);
        pkt->AddHeader(vbh);
        pkt->AddHeader(ash);
				SetDelayTimer(pkt,l*JITTER);
				// !!! need to re-think
			}
			else{
				// CalculatePosition(pkt);
				// No the target forwared
				l=Advance(pkt);
				//h=Projection(pkt);  //never used...
				if (IsCloseEnough(pkt)) {
					// printf("vectorbasedforward:%d I am close enough for the interest\n",here_.addr_);
					MACprepare(pkt);
					MACsend(pkt,m_rand->GetValue()*JITTER);//!!!! need to re-think
				}
				else {
					//  printf("vectorbasedforward:%d I am not close enough for the interest  \n",here_.addr_);
					pkt=0;
				}
			}
		}
		// pkt=0;
		return;




	case TARGET_DISCOVERY:
		// from other nodes hitted by the packet, it is supposed
		// to be the one hop away from the sink

		// printf("Vectorbasedforward(%d,%d):it is target-discovery  packet(%d)! it target id is %d  coordinate is %f,%f,%f and range is %f\n",here_.addr_,here_.port_,vbh.GetPkNum(),vbh.GetTargetAddr(),vbh.GetExtraInfo().t.x, vbh.GetExtraInfo().t.y,vbh.GetExtraInfo().t.z,vbh.GetRange());
		if (GetNetDevice()->GetAddress()==vbh.GetTargetAddr()) {
			//printf("Vectorbasedforward(%d,??%d):it is target-discovery  packet(%d)! it target id is %d  coordinate is %f,%f,%f and range is %f\n",here_.addr_,here_.port_,vbh.GetPkNum(),vbh.GetTargetAddr(),vbh.GetExtraInfo().t.x, vbh.GetExtraInfo().t.y,vbh.GetExtraInfo().t.z,vbh.GetRange());
			// AquaSimAddress *hashPtr= PktTable.GetHash(vbh.GetSenderAddr(), vbh.GetPkNum());
			// Received this packet before ?
			// if (hashPtr == NULL) {

			//CalculatePosition(pkt); not necessary with mobilitymodel
			DataForSink(pkt);
      NS_LOG_INFO("AquaSimVBF::ConsiderNew: target is " << GetNetDevice()->GetAddress());
			// } //New data Process this data
			//
		} else  {pkt=0;}
		return;

	case SOURCE_DISCOVERY:
		pkt=0;
		// other nodes already claim to be the source of this interest
		//   SourceTable.PutInHash(vbh);
		return;


	case DATA_READY:
		//  printf("Vectorbasedforward(%d,%d):it is data ready packet(%d)! it target id is %d \n",here_.addr_,here_.port_,vbh->pk_num,vbh->target_id.addr_);
		from_nodeAddr = vbh.GetSenderAddr();
		if (GetNetDevice()->GetAddress() == from_nodeAddr) {
			// come from the same node, broadcast it
			MACprepare(pkt);
			MACsend(pkt,m_rand->GetValue()*JITTER);
			return;
		}
		//CalculatePosition(pkt); not necessary with mobilitymodel
		if (GetNetDevice()->GetAddress()==vbh.GetTargetAddr())
		{
		  NS_LOG_INFO("AquaSimVBF::ConsiderNew: target is " << GetNetDevice()->GetAddress());
			DataForSink(pkt); // process it
		}
		else{
			// printf("Vectorbasedforward: %d is the not  target\n", here_.addr_);
			MACprepare(pkt);
			MACsend(pkt, m_rand->GetValue()*JITTER);
		}
		return;

	/*
	   case DATA_READY :

	   // put source_agent in source list of routing table
	   agentPtr = new Agent_List;
	   AGT_ADDR(agentPtr) = vbh.GetSenderAddr();
	   agentPtr->next = routing_table[dtype].source;
	   routing_table[dtype].source = agentPtr;

	   // !! this part will be modified later
	   God::instance()->AddSource(dtype, (vbh.GetSenderAddr()));

	   gen_pkt = PrepareMessage(dtype, vbh.GetSenderAddr(), DATA_REQUEST);
	   gen_vbh = HDR_UWVB(gen_pkt);
	   //      gen_vbh->report_rate = ORIGINAL;
     if (!SendUp(p))
        NS_LOG_WARN("DataForSink: Something went wrong when passing packet up to dmux.");
	   pkt=0;
	   return;
	 */

	case AS_DATA:
    NS_LOG_INFO("AquaSimVBF::ConsiderNew: data packet");
		// printf("Vectorbasedforward(%d,%d):it is data packet(%d)! it target id is %d  coordinate is %f,%f,%f and range is %f\n",here_.addr_,here_.port_,vbh->pk_num,vbh->target_id.addr_,vbh->info.tx, vbh->info.ty,vbh->info.tz,vbh->range);
		//  printf("Vectorbasedforward(%d):it is data packet(%d)\n",here_.addr_,vbh->pk_num);

from_nodeAddr = vbh.GetForwardAddr();

std::cout << "DEBUG AS_DATA: Node="
          << GetNetDevice()->GetAddress()
          << " PreviousForwarder=" << from_nodeAddr
          << " Target=" << vbh.GetTargetAddr()
          << std::endl;

if (m_selfHealing) {
    HandleSelfHealingData(pkt);
    return;
}

if (GetNetDevice()->GetAddress() == from_nodeAddr) {
    // Packet is being processed by its previous forwarder
    MACprepare(pkt);
    MACsend(pkt,0);
    return;
}
		//CalculatePosition(pkt); not necessary with mobilitymodel
		//  printf("vectorbasedforward: after MACprepare(pkt)\n");
		l=Advance(pkt);
		//h=Projection(pkt);  //never used...


		if (GetNetDevice()->GetAddress()==vbh.GetTargetAddr())
		{
			// Requirement 4: Terminal Sink ACK (status = 2) to previous forwarder
			SendRLFeedback(vbh.GetForwardAddr(), vbh.GetPkNum(), 2);
			DataForSink(pkt); // process it
			return;
		}

		else{
			//  printf("Vectorbasedforward: %d is the not  target\n", here_.addr_);
			bool closeEnough = IsCloseEnough(pkt);

std::cout << "DEBUG CLOSE ENOUGH: Node="
          << GetNetDevice()->GetAddress()
          << " Result=" << closeEnough
          << std::endl;

if (closeEnough) {
        Vector * p1;
        p1=new Vector[1];
        p1[0].x=vbh.GetExtraInfo().f.x;
        p1[0].y=vbh.GetExtraInfo().f.y;
        p1[0].z=vbh.GetExtraInfo().f.z;
				double delay=CalculateDelay(pkt,p1);  //TODO should just pass the Vector for easier memory management here.
// Reinforcement Learning: calculate current state
double residualEnergy =
    GetNetDevice()->EnergyModel()->GetEnergy();

Vector previous = vbh.GetExtraInfo().f;
Vector target = vbh.GetExtraInfo().t;
Vector current = GetNetDevice()->GetPosition();

double previousDistance =
    CalculateDistance(previous, target);

double currentDistance =
    CalculateDistance(current, target);

double progress = previousDistance - currentDistance;

int rlState = GetRLState(residualEnergy, progress);
int rlAction = SelectRLAction(rlState);

int nodeId = AquaSimAddress::ConvertFrom(
    GetNetDevice()->GetAddress()).GetAsInt();

// Requirement 1 & 2: Cleanup and check completed experiences to prevent re-creation
CleanupCompletedExperiences();
auto experienceKey = std::make_pair(nodeId, vbh.GetPkNum());

if (m_completedExperiences.find(experienceKey) != m_completedExperiences.end())
{
    m_recreatedExperiencesBlocked++;
    std::cout << "DEBUG: Blocked re-creation of completed experience. Node="
              << nodeId << " Packet=" << vbh.GetPkNum() << std::endl;
    delete p1;
    pkt = 0;
    return;
}

// Requirement 3 & 5: RL_AVOID local reward evaluation and immediate update
if (rlAction == RL_AVOID)
{
    double avoidReward = 0.0;
    int baseState = rlState % 4;
    if (baseState == 0) avoidReward = 5.0;       // Low energy, poor progress: optimal battery conservation
    else if (baseState == 2) avoidReward = 2.0;  // High energy, poor progress: loop prevention
    else if (baseState == 1) avoidReward = -1.0; // Low energy, good progress: sacrificed viable advancement
    else if (baseState == 3) avoidReward = -5.0; // High energy, good progress: faulty drop of viable packet

    RecordEnvironmentalReward(rlState, RL_AVOID, avoidReward, rlState);
    if (m_enableContinuousLearning)
    {
        m_qUpdatesAvoidCount++;
    }
    if (avoidReward > 0.0) m_positiveRewardsCount++;
    else m_negativeRewardsCount++;

    std::cout << "RL AVOID Local Update: Node=" << nodeId
              << " Packet=" << vbh.GetPkNum()
              << " State=" << rlState
              << " Reward=" << avoidReward
              << " New Q-value=" << m_qTable[{rlState, RL_AVOID}]
              << std::endl;

    m_completedExperiences[experienceKey] = Simulator::Now();

    delete p1;
    pkt = 0;
    return;
}

// Requirement 4 & 5: For FORWARD and DEFER, store experience and schedule ACK timeout
if (m_rlExperiences.find(experienceKey) == m_rlExperiences.end())
{
    m_rlExperiences[experienceKey] = {
        rlState,
        rlAction,
        progress,
        residualEnergy
    };

    std::cout << "DEBUG EXPERIENCE STORED: Node="
              << nodeId
              << " Packet=" << vbh.GetPkNum()
              << std::endl;

    NS_LOG_INFO("RL Experience Stored: Node="
        << nodeId
        << " Packet=" << vbh.GetPkNum()
        << " State=" << rlState
        << " Action=" << rlAction);

    // Schedule ACK timeout (configurable duration m_ackTimeout)
    m_ackTimeoutEvents[experienceKey] = Simulator::Schedule(
        Seconds(m_ackTimeout),
        &AquaSimVBF::AckTimeout,
        this,
        nodeId,
        vbh.GetPkNum());
}

// Requirement 2: 1-hop ACK confirms packet was successfully received
// and accepted as an eligible forwarding candidate
// Suppress ACK if previous forwarder is source node 12 (source has no forwarding Q-table)
if (progress > 0.0 && vbh.GetForwardAddr().GetAsInt() != 12)
{
    SendRLFeedback(vbh.GetForwardAddr(), vbh.GetPkNum(), 1);
}

        delete p1;
				double d2=(Distance(pkt)-m_device->GetPhy()->GetTransRange())/ns3::SOUND_SPEED_IN_WATER;
				//printf("Vectorbasedforward: I am  not  target delay is %f d2=%f distance=%f\n",(sqrt(delay)*DELAY+d2*2),d2,Distance(pkt));
        //std::cout << "DElay is " << (sqrt(delay)*DELAY+d2*2) << " d2 is " << d2 << " distance is " << Distance(pkt) << "\n";
        // Apply Reinforcement Learning action
if (rlAction == RL_FORWARD)
{
    SetDelayTimer(pkt, (sqrt(delay) * DELAY + d2 * 2));
}
else if (rlAction == RL_DEFER)
{
    double extraDelay = 2.0;
    SetDelayTimer(pkt, (sqrt(delay) * DELAY + d2 * 2 + extraDelay));
}
			}
			else { pkt=0; }
		}
		return;

	default:

		pkt=0;
		break;
	}
}


void
AquaSimVBF::Reset()
{
	PktTable.Reset();
	/*
	   for (int i=0; i<MAX_DATA_TYPE; i++) {
	   routing_table[i].Reset();
	   }
	 */
}

void
AquaSimVBF::Terminate()
{
  NS_LOG_DEBUG("AquaSimVBF::Terminate: Node=" << GetNetDevice()->GetAddress() <<
    ": remaining energy=" << GetNetDevice()->EnergyModel()->GetEnergy() <<
    ", initial energy=" << GetNetDevice()->EnergyModel()->GetInitialEnergy());
}

void
AquaSimVBF::StopSource()
{
	/*
	   Agent_List *cur;

	   for (int i=0; i<MAX_DATA_TYPE; i++) {
	   for (cur=routing_table[i].source; cur!=NULL; cur=AGENT_NEXT(cur) ) {
	   SEND_MESSAGE(i, AGT_ADDR(cur), DATA_STOP);
	   }
	   }
	 */
}


Ptr<Packet>
AquaSimVBF::CreatePacket()
{
  NS_LOG_FUNCTION(this);

	Ptr<Packet> pkt = Create<Packet>();

	if (pkt==nullptr) return NULL;

  AquaSimHeader ash;
  VBHeader vbh;
	ash.SetSize(36);
	vbh.SetTs(Simulator::Now().ToDouble(Time::S));

	//!! I add new part

	vbh.SetExtraInfo_o(GetNetDevice()->GetPosition());
	vbh.SetExtraInfo_f(GetNetDevice()->GetPosition());

  pkt->AddHeader(vbh);
  pkt->AddHeader(ash);
	return pkt;
}


Ptr<Packet>
AquaSimVBF::PrepareMessage(unsigned int dtype,
                            AquaSimAddress to_addr,
                            int msg_type)
{
	Ptr<Packet> pkt = Create<Packet>();
  VBHeader vbh;
  AquaSimHeader ash;

	vbh.SetMessType(msg_type);
	vbh.SetPkNum(m_pkCount);
	m_pkCount++;
	vbh.SetSenderAddr(AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()));
	vbh.SetDataType(dtype);
	vbh.SetForwardAddr(AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()));

	vbh.SetTs(Simulator::Now().ToDouble(Time::S));
	//    vbh->num_next = 1;
	// I am not sure if we need this
	// vbh->next_nodes[0] = to_addr;


	// I am not sure if we need it?
	/*
	   iph->src_ = here_;
	   iph->dst_ = to_addr;
	 */
  pkt->AddHeader(vbh);
  pkt->AddHeader(ash);
	return pkt;
}

void
AquaSimVBF::MACprepare(Ptr<Packet> pkt)
{
  AquaSimHeader ash;
  VBHeader vbh;
  pkt->RemoveHeader(ash);
  pkt->RemoveHeader(vbh);

  vbh.SetForwardAddr(AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()));

	ash.SetErrorFlag(false);
	// printf("vectorbased: the mac_Broadcast is:%d\n",MAC_BROADCAST);
	ash.SetNextHop(AquaSimAddress::GetBroadcast());
	//ash.addr_type() = NS_AF_ILINK;
	// ash.SetTxTime(Seconds(0));
	// printf("vectorbased: the address type is :%d and suppose to be %d and  nexthop %d MAC_BROAD %d\n", ash->addr_type(),NS_AF_ILINK,ash->next_hop(),MAC_BROADCAST);
	ash.SetDirection(AquaSimHeader::DOWN);

	/*if(!GetNetDevice()->GetSinkStatus()) {       //!! I add new part
    f = Vector(GetNetDevice()->CX(),
                  GetNetDevice()->CY(),
                  GetNetDevice()->CZ());
	}
	else{*/
    Ptr<MobilityModel> model = GetNetDevice()->GetNode()->GetObject<MobilityModel>();
	//}
  vbh.SetExtraInfo_f(model->GetPosition());

  if (m_selfHealing)
  {
    m_lastControlOrDataTxTime = Simulator::Now().GetSeconds();
    VbfRouteTag rtag;
    if (pkt->PeekPacketTag(rtag))
    {
      pkt->RemovePacketTag(rtag);
    }
    rtag.SetSenderPos(model->GetPosition());
    rtag.SetSenderBestQ(GetBestNeighborQ());
    if (GetNetDevice()->EnergyModel())
    {
      rtag.SetSenderEnergy(GetNetDevice()->EnergyModel()->GetEnergy());
      rtag.SetSenderInitEnergy(GetNetDevice()->EnergyModel()->GetInitialEnergy());
    }
    if (GetNetDevice()->GetPhy())
    {
      rtag.SetSenderTxRange(GetNetDevice()->GetPhy()->GetTransRange());
    }
    pkt->AddPacketTag(rtag);
  }

  pkt->AddHeader(vbh);
  pkt->AddHeader(ash);
	// printf("vectorbasedforward: last line MACprepare\n");
}


void
AquaSimVBF::MACsend(Ptr<Packet> pkt, double delay)
{
  NS_LOG_INFO("MACsend: delay " << delay << " at time " << Simulator::Now().GetSeconds());
  AquaSimHeader ash;
  VBHeader vbh;
  //AquaSimPtTag ptag;
  pkt->RemoveHeader(ash);
  pkt->RemoveHeader(vbh);
  //pkt->RemovePacketTag(ptag);

	// I don't understand why it works like this way
	/*
	   if (vbh.GetMessType() == AS_DATA)
	   ash->size() = (God::instance()->data_pkt_size) + 4*(vbh.GetPkNum() - 1);
	   else
	   ash->size() = 36 + 4*(vbh.GetPkNum() -1);
	 */


	/*
	   if (vbh.GetMessType() == AS_DATA)
	   // ash->size() = (God::instance()->data_pkt_size)+12 ;
	   ash->size() = 65+12 ;
	   else
	   ash->size() =32;
	 */




	//if(!ll) printf("ok, the LL is empty\n");
	//ptag.SetPacketType(PT_UWVB);
	//printf("vectorbased: the address type is :%d uid is %d\n", ash->addr_type(),pkt->uid_);
	//printf("vectorbased: the packet type is :%d\n", ptag.GetPacketType());
	// ll->handle(pkt);
  pkt->AddHeader(vbh);
  pkt->AddHeader(ash);

  Simulator::Schedule(Seconds(delay),&AquaSimRouting::SendDown,this,
                        pkt,ash.GetNextHop(),Seconds(0));
}


void
AquaSimVBF::DataForSink(Ptr<Packet> pkt)
{
  if (!SendUp(pkt))
    NS_LOG_WARN("DataForSink: Something went wrong when passing packet up to dmux.");
}


void
AquaSimVBF::SetDelayTimer(Ptr<Packet> pkt, double c)
{
  NS_LOG_FUNCTION(this << c);
  if(c<0)c=0;
  Simulator::Schedule(Seconds(c),&AquaSimVBF::Timeout,this,pkt);
}

void
AquaSimVBF::Timeout(Ptr<Packet> pkt)
{
  VBHeader vbh;
  AquaSimHeader ash;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);
	unsigned char msg_type =vbh.GetMessType();
	vbf_neighborhood  *hashPtr;
	//Ptr<Packet> p1;

	switch (msg_type) {

	case AS_DATA:
		hashPtr= PktTable.GetHash(vbh.GetSenderAddr(), vbh.GetPkNum());
		if (hashPtr != NULL) {
			int num_neighbor=hashPtr->number;
			// printf("vectorbasedforward: node %d have received %d when wake up at %f\n",here_.addr_,num_neighbor,NOW);
			if (num_neighbor!=1) {

				/*AlohaOverhear can guarantee that the packet be successfully deliveried to next hop,
				 * so we release the pkt if overhearing other neighbors send this pkt.
				 */
				/* if( m_useOverhear )
				   {
				         pkt=0;
				         return;
				   }*/

				// Some guys transmit the data before me
				if (num_neighbor==MAX_NEIGHBOR) {
					//I have too many neighbors, I quit
					pkt=0;
					return;
				}
				else //I need to calculate my delay time again
				{
					int i=0;
					Vector* tp;
					tp=new Vector[1];

					tp[0].x=hashPtr->neighbor[i].x;
					tp[0].y=hashPtr->neighbor[i].y;
					tp[0].z=hashPtr->neighbor[i].z;
					double tdelay=CalculateDelay(pkt,tp);
					// double tdelay=5;
					i++;
					double c=1;
					while (i<num_neighbor) {
						c=c*2;
						tp[0].x=hashPtr->neighbor[i].x;
						tp[0].y=hashPtr->neighbor[i].y;
						tp[0].z=hashPtr->neighbor[i].z;
						double t2delay=CalculateDelay(pkt,tp);
						if (t2delay<tdelay)
							tdelay=t2delay;
						i++;
					}

					delete tp;
					if(tdelay<=(m_priority/c)) {
						MACprepare(pkt);
						MACsend(pkt,0);
					}
					else{
						pkt=0; //to much overlap, don;t send
          }
				}// end of calculate my new delay time
			}
			else{// I am the only neighbor
				Vector* tp;
				tp=new Vector[1];
				tp[0].x=vbh.GetExtraInfo().f.x;
				tp[0].y=vbh.GetExtraInfo().f.y;
				tp[0].z=vbh.GetExtraInfo().f.z;
				double delay=CalculateDelay(pkt,tp);

				delete tp;
				if (delay<=m_priority) {
					// printf("vectorbasedforward: !!%f\n",delay);
					MACprepare(pkt);
					MACsend(pkt,0);
				}
				else  {pkt=0; }
				// printf("vectorbasedforward:  I%d am the only neighbor, I send it out at %f\n",here_.addr_,NOW);
				return;
			}
		}
		break;
	default:
		pkt=0;
		break;
	}
}

void
AquaSimVBF::CalculatePosition(Ptr<Packet> pkt)
{
  //not used.
  VBHeader vbh;
  AquaSimHeader ash;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);
	double fx=vbh.GetExtraInfo().f.x;
	double fy=vbh.GetExtraInfo().f.y;
	double fz=vbh.GetExtraInfo().f.z;

	double dx=vbh.GetExtraInfo().d.x;
	double dy=vbh.GetExtraInfo().d.y;
	double dz=vbh.GetExtraInfo().d.z;

	GetNetDevice()->CX()=fx+dx;
	GetNetDevice()->CY()=fy+dy;
	GetNetDevice()->CZ()=fz+dz;
	// printf("vectorbased: my position is computed as (%f,%f,%f)\n",GetNetDevice()->CX_, GetNetDevice()->CY_,GetNetDevice()->CZ_);
}

double
AquaSimVBF::CalculateDelay(Ptr<Packet> pkt,Vector* p1)
{
  VBHeader vbh;
  AquaSimHeader ash;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);
	double fx=p1->x;
	double fy=p1->y;
	double fz=p1->z;

  Vector pos = GetNetDevice()->GetPosition();
	double dx=pos.x-fx;
	double dy=pos.y-fy;
	double dz=pos.z-fz;

	double tx=vbh.GetExtraInfo().t.x;
	double ty=vbh.GetExtraInfo().t.y;
	double tz=vbh.GetExtraInfo().t.z;

	double dtx=tx-fx;
	double dty=ty-fy;
	double dtz=tz-fz;

	double dp=dx*dtx+dy*dty+dz*dtz;

	// double a=Advance(pkt);
	double p=Projection(pkt);
	double d=sqrt((dx*dx)+(dy*dy)+ (dz*dz));
	double l=sqrt((dtx*dtx)+(dty*dty)+ (dtz*dtz));
  double cos_theta;
  if (d ==0 || l==0) cos_theta=0;
  else cos_theta=dp/(d*l);
	// double delay=(TRANSMISSION_DISTANCE-d*cos_theta)/TRANSMISSION_DISTANCE;
	double delay=(p/m_width) +((m_device->GetPhy()->GetTransRange()-d*cos_theta)/m_device->GetPhy()->GetTransRange());
	// double delay=(p/m_width) +((TRANSMISSION_DISTANCE-d)/TRANSMISSION_DISTANCE)+(1-cos_theta);
	//printf("vectorbased: node(%d) projection is %f, and cos is %f, and d is %f)\n",here_.addr_,p, cos_theta, d);
  NS_LOG_DEBUG("CalculateDelay(" << GetNetDevice()->GetAddress() << ") projection is "
      << p << ", cos is " << cos_theta << " and d is " << d << " and total delay is " << delay);
  return delay;
}

double
AquaSimVBF::Distance(Ptr<Packet> pkt)
{
  VBHeader vbh;
  AquaSimHeader ash;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);
  double tx=vbh.GetExtraInfo().f.x;
	double ty=vbh.GetExtraInfo().f.y;
	double tz=vbh.GetExtraInfo().f.z;
	// printf("vectorbased: the target is %lf,%lf,%lf \n",tx,ty,tz);
  Vector pos = GetNetDevice()->GetPosition();
	//double x=GetNetDevice()->CX(); //change later
	//double y=GetNetDevice()->CY();// printf(" Vectorbasedforward: I am in advanced\n");
	//double z=GetNetDevice()->CZ();
	// printf("the target is %lf,%lf,%lf and my coordinates are %lf,%lf,%lf\n",tx,ty,tz,x,y,z);
	return sqrt((tx-pos.x)*(tx-pos.x)+(ty-pos.y)*(ty-pos.y)+ (tz-pos.z)*(tz-pos.z));
}

double
AquaSimVBF::Advance(Ptr<Packet> pkt)
{
  VBHeader vbh;
  AquaSimHeader ash;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);
	double tx=vbh.GetExtraInfo().t.x;
	double ty=vbh.GetExtraInfo().t.y;
	double tz=vbh.GetExtraInfo().t.z;
	// printf("vectorbased: the target is %lf,%lf,%lf \n",tx,ty,tz);
  Vector pos = GetNetDevice()->GetPosition();
	//double x=GetNetDevice()->CX(); //change later
	//double y=GetNetDevice()->CY();// printf(" Vectorbasedforward: I am in advanced\n");
	//double z=GetNetDevice()->CZ();
	// printf("the target is %lf,%lf,%lf and my coordinates are %lf,%lf,%lf\n",tx,ty,tz,x,y,z);
	return sqrt((tx-pos.x)*(tx-pos.x)+(ty-pos.y)*(ty-pos.y)+ (tz-pos.z)*(tz-pos.z));
}

double
AquaSimVBF::Projection(Ptr<Packet> pkt)
{
  VBHeader vbh;
  AquaSimHeader ash;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);

	double tx=vbh.GetExtraInfo().t.x;
	double ty=vbh.GetExtraInfo().t.y;
	double tz=vbh.GetExtraInfo().t.z;

  Vector o;
	//double ox, oy, oz;

	if( !m_hopByHop )
	{
		//printf("vbf is used\n");
		o.x=vbh.GetExtraInfo().o.x;
		o.y=vbh.GetExtraInfo().o.y;
		o.z=vbh.GetExtraInfo().o.z;
	}
	else{
		//printf("m_hopByHop vbf is used\n");
		o.x=vbh.GetExtraInfo().f.x;
		o.y=vbh.GetExtraInfo().f.y;
		o.z=vbh.GetExtraInfo().f.z;
	}

  //NOTE below may not work if the nodes are mobile.
	/*double x=GetNetDevice()->CX();
	double y=GetNetDevice()->CY();
	double z=GetNetDevice()->CZ();
  */
  Vector myPos = GetNetDevice()->GetPosition();

	double wx=tx-o.x;
	double wy=ty-o.y;
	double wz=tz-o.z;

	double vx=myPos.x-o.x;
	double vy=myPos.y-o.y;
	double vz=myPos.z-o.z;

	double cross_product_x=vy*wz-vz*wy;
	double cross_product_y=vz*wx-vx*wz;
	double cross_product_z=vx*wy-vy*wx;

	double area=sqrt(cross_product_x*cross_product_x+
	                 cross_product_y*cross_product_y+cross_product_z*cross_product_z);
	double length=sqrt((tx-o.x)*(tx-o.x)+(ty-o.y)*(ty-o.y)+ (tz-o.z)*(tz-o.z));
	// printf("vectorbasedforward: the area is %f and length is %f\n",area,length);
  NS_LOG_DEBUG("Projection: area is " << area << " length is " << length);
  if (length==0) return 0;
	return area/length;
}

bool
AquaSimVBF::IsTarget(Ptr<Packet> pkt)
{
  VBHeader vbh;
  AquaSimHeader ash;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);
	if (vbh.GetTargetAddr().GetAsInt()==0) {

		//  printf("vectorbased: advanced is %lf and my range is %f\n",Advance(pkt),vbh.GetRange());
		return (Advance(pkt)<vbh.GetRange());
	}
	else return(GetNetDevice()->GetAddress()==vbh.GetTargetAddr());
}


bool
AquaSimVBF::IsCloseEnough(Ptr<Packet> pkt)
{
  //VBHeader vbh;
  //AquaSimHeader ash;
  //pkt->RemoveHeader(ash);
  //pkt->PeekHeader(vbh);
  //pkt->AddHeader(ash);

  //double range=vbh.GetRange();  //unused
	//double range=m_width;

	//  printf("underwatersensor: The m_width is %f\n",range);
	//double ox=vbh.GetExtraInfo().o.x;  //unused
	//double oy=vbh.GetExtraInfo().o.y;  //unused
	//double oz=vbh.GetExtraInfo().o.z;  //unused

	/*
  double tx=vbh.GetExtraInfo().t.x;
	double ty=vbh.GetExtraInfo().t.y;
	double tz=vbh.GetExtraInfo().t.z;

	double fx=vbh.GetExtraInfo().f.x;
	double fy=vbh.GetExtraInfo().f.y;
	double fz=vbh.GetExtraInfo().f.z;
  */  //currently unused...

	//double x=GetNetDevice()->CX();  //unused  //change later
	//double y=GetNetDevice()->CY();  //unused
	//double z=GetNetDevice()->CZ();  //unused

	//double d=sqrt((tx-fx)*(tx-fx)+(ty-fy)*(ty-fy)+(tz-fz)*(tz-fz));  //unused
	//double l=sqrt((tx-ox)*(tx-ox)+(ty-oy)*(ty-oy)+ (tz-oz)*(tz-oz));
	//double l=Advance(pkt);  //unused
	// if (l<range)
	// {
	// printf("vectorbasedforward: IsClose?too close! it should be target!\n");
	// return true;
	// }
	// else {
	//double c=d/l;
	double c=1;
	// if ((d<=range)&&((z-oz)<0.01))  return true;
	if ((Projection(pkt)<=(c*m_width)))  return true;
	return false;

}

void AquaSimVBF::PrintRLStats()
{
  int nodeId = AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()).GetAsInt();
  std::cout << "\n=== RL Diagnostics Node " << nodeId << " ==="
            << "\n  ACKs Sent: " << m_acksSentCount
            << "\n  ACKs Received: " << m_acksRecvCount
            << "\n  ACK Timeouts: " << m_ackTimeoutsCount
            << "\n  Consecutive Timeouts: " << m_consecutiveTimeouts
            << "\n  Duplicate/Stale ACKs: " << m_duplicateAcksCount
            << "\n  Positive Rewards: " << m_positiveRewardsCount
            << "\n  Negative Rewards: " << m_negativeRewardsCount
            << "\n  Cumulative Reward: " << m_cumulativeReward
            << "\n  Reward Events: " << m_rewardEventsCount
            << "\n  Q-Updates Total: " << m_qUpdatesCount
            << "\n  Q-Updates (FORWARD): " << m_qUpdatesForwardCount
            << "\n  Q-Updates (DEFER): " << m_qUpdatesDeferCount
            << "\n  Q-Updates (AVOID): " << m_qUpdatesAvoidCount
            << "\n  Recreated Experiences Blocked: " << m_recreatedExperiencesBlocked
            << "\n  Completed Experiences History: " << m_completedExperiences.size()
            << "\n  Pending Timeout Events: " << m_ackTimeoutEvents.size()
            << "\n  Q-Table Values (" << (m_use16States ? "16 States" : "8 States") << "):";
  int numStates = m_use16States ? 16 : 8;
  for (int s = 0; s < numStates; s++) {
    std::cout << "\n    State " << s << ": FWD=" << m_qTable[{s, RL_FORWARD}]
              << " DEF=" << m_qTable[{s, RL_DEFER}]
              << " AVD=" << m_qTable[{s, RL_AVOID}];
  }
  std::cout << "\n  State Visits (" << (m_use16States ? "16 States" : "8 States") << "):";
  for (int s = 0; s < numStates; s++) {
    auto it = m_stateVisits.find(s);
    uint32_t v = (it != m_stateVisits.end()) ? it->second : 0;
    std::cout << "\n    State " << s << ": Visits=" << v;
  }
  std::cout << "\n  Pending Experiences: " << m_rlExperiences.size()
            << "\n  SelfHealing: " << (m_selfHealing ? "ON" : "OFF")
            << "\n  EnableRLSelection: " << (m_enableRlSelection ? "ON" : "OFF")
            << "\n  Known Neighbors: " << m_neighborTable.size()
            << "\n  Candidates Evaluated Total: " << m_candidatesEvaluatedTotal
            << "\n  Recovery Successes: " << m_recoverySuccessCount
            << "\n  Recovery Failures: " << m_recoveryFailuresCount
            << "\n  Duplicates Suppressed: " << m_dupSuppressedCount
            << "\n  Beacons Sent: " << m_beaconsSentCount
            << "\n  Beacons Deferred: " << m_beaconsDeferredCount
            << "\n  Neighbor Recoveries: " << m_neighborRecoveryCount
            << "\n==================================\n";
}

void AquaSimVBF::DoInitialize()
{
  int nId = (m_device && m_device->GetNode()) ? m_device->GetNode()->GetId() : 0;
  std::cout << "[Q-TABLE-INIT] Node=" << nId
            << " StateModel=" << (m_use16States ? "16_STATE_ENERGY_TIER" : "8_STATE_LEGACY")
            << " StateCount=" << (m_use16States ? 16 : 8)
            << " RLWeight=" << m_rlWeight << std::endl;
  if (!m_loadQTablePath.empty())
  {
    LoadQTable(m_loadQTablePath);
  }
  AquaSimRouting::DoInitialize();
}

double AquaSimVBF::GetBestNeighborQ() const
{
  // Value of this node's best onward route = highest Q among neighbours it may still use.
  bool found = false;
  double best = 0.0;
  for (const auto &kv : m_neighborQ)
  {
    auto nbIt = m_neighborTable.find(kv.first);
    if (nbIt != m_neighborTable.end() &&
        (nbIt->second.isFailed || nbIt->second.healthState == NEIGHBOR_FAILED))
    {
      continue;
    }
    if (!found || kv.second > best)
    {
      best = kv.second;
      found = true;
    }
  }
  return found ? best : 0.0;
}

void AquaSimVBF::WriteNodeQTable(std::ostream &out)
{
  uint16_t addr = AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()).GetAsInt();
  int numStates = m_use16States ? 16 : 8;
  out << "NODE " << addr << "\n";
  for (int s = 0; s < numStates; ++s) {
    for (int a = 0; a < 3; ++a) {
      out << "Q " << s << " " << a << " " << m_qTable[{s, a}] << "\n";
    }
  }
  for (int cs = 0; cs < 24; ++cs) {
    out << "CAND " << cs << " " << m_candStateQ[cs] << "\n";
  }
  for (const auto &kv : m_neighborQ) {
    out << "NBQ " << kv.first << " " << kv.second << "\n";
  }
  out << "END\n";
}

void AquaSimVBF::SaveQTable(const std::string &path)
{
  // Single-node save (kept for the DoDispose / attribute path). The simulation
  // script saves ALL nodes into one file via WriteNodeQTable().
  std::ofstream out(path.c_str());
  if (!out.is_open())
  {
    std::cout << "[Q-TABLE-SAVE-FAIL] Cannot open: " << path << std::endl;
    return;
  }
  out << "MODEL " << (m_use16States ? "16_STATE" : "8_STATE") << "\n";
  out << "FORMAT PER_NODE_V2\n";
  WriteNodeQTable(out);
  out.close();
  uint16_t addr = AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()).GetAsInt();
  std::cout << "[Q-TABLE-SAVED] Node=" << addr << " Path=" << path
            << " Model=" << (m_use16States ? "16_STATE" : "8_STATE") << std::endl;
}

void AquaSimVBF::LoadQTable(const std::string &path)
{
  // Supports two formats:
  //  * PER_NODE_V2: "NODE <addr>" sections -> each node loads only its own section
  //  * legacy single table (no NODE lines)  -> every node loads the same table
  std::ifstream in(path.c_str());
  if (!in.is_open())
  {
    std::cout << "[Q-TABLE-LOAD-FAIL] Cannot open: " << path << std::endl;
    return;
  }
  uint16_t myAddr = AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress()).GetAsInt();
  std::string tag;
  int count = 0;
  int nbCount = 0;
  std::string fileModel = "UNKNOWN";
  bool perNode = false;
  bool inMySection = true;   // legacy files: everything applies
  bool foundMySection = false;
  while (in >> tag) {
    if (tag == "MODEL") {
      in >> fileModel;
      std::string currentModel = m_use16States ? "16_STATE" : "8_STATE";
      if (fileModel != currentModel) {
        std::cout << "[Q-TABLE-WARN] Model mismatch: file is " << fileModel
                  << ", router is configured as " << currentModel << std::endl;
      }
    } else if (tag == "FORMAT") {
      std::string fmt; in >> fmt;
    } else if (tag == "NODE") {
      uint32_t a; in >> a;
      perNode = true;
      inMySection = (a == myAddr);
      if (inMySection) foundMySection = true;
    } else if (tag == "END") {
      if (perNode) inMySection = false;
    } else if (tag == "Q") {
      int s, a; double q;
      if (in >> s >> a >> q && inMySection) { m_qTable[{s, a}] = q; count++; }
    } else if (tag == "CAND") {
      int cs; double q;
      if (in >> cs >> q && inMySection) { m_candStateQ[cs] = q; count++; }
    } else if (tag == "NBQ") {
      uint32_t nb; double q;
      if (in >> nb >> q && inMySection) {
        m_neighborQ[static_cast<uint16_t>(nb)] = q;
        nbCount++;
        std::cout << "[NBQ-LOADED] Node=" << myAddr << " Neighbor=" << nb << " Q=" << q << std::endl;
      }
    }
  }
  in.close();
  std::cout << "[Q-TABLE-LOADED] Node=" << myAddr << " Path=" << path
            << " Model=" << fileModel
            << " Format=" << (perNode ? "PER_NODE" : "LEGACY_SHARED")
            << " FoundOwnSection=" << ((perNode && foundMySection) || !perNode ? 1 : 0)
            << " Entries=" << count << " NeighborQ=" << nbCount << std::endl;
}

void AquaSimVBF::DoDispose()
{
  PrintRLStats();
  if (!m_saveQTablePath.empty())
  {
    SaveQTable(m_saveQTablePath);
  }
  if (m_beaconEvent.IsRunning())
  {
    m_beaconEvent.Cancel();
  }
  for (auto &entry : m_ackTimeoutEvents)
  {
    if (entry.second.IsRunning())
    {
      entry.second.Cancel();
    }
  }
  m_ackTimeoutEvents.clear();
  for (auto &exp : m_rlExperiences)
  {
    exp.second.savedPkt = 0;
  }
  m_rlExperiences.clear();
  m_completedExperiences.clear();
  m_neighborTable.clear();
  m_neighborQ.clear();
  m_candStateQ.clear();
  m_seenDataPkts.clear();
  m_seenDataOrder.clear();
  m_rand=0;
  AquaSimRouting::DoDispose();
}

void AquaSimVBF::SetTargetPos(Vector pos)
{
  m_targetPos = pos;
}

void
AquaSimVBF::SendNeighborBeacon()
{
  if (!m_selfHealing || !m_device || !m_device->GetNode())
  {
    return;
  }
  if (m_device->FailureStatus())
  {
    // Keep dormant wakeup timer without transmitting any RF packet while failed,
    // so transiently failed nodes can resume beaconing upon restoration.
    double span = std::min(0.15 * m_beaconInterval, std::max(0.2, 0.35 * (m_neighborExpiry - m_beaconInterval)));
    double retryDelay = std::max(1.0, m_beaconInterval + (m_rand ? m_rand->GetValue(-span, span) : 0.0));
    m_beaconEvent = Simulator::Schedule(Seconds(retryDelay), &AquaSimVBF::SendNeighborBeacon, this);
    return;
  }
  double resEnergy = m_device->EnergyModel() ? m_device->EnergyModel()->GetEnergy() : 100.0;
  double initEnergy = m_device->EnergyModel() ? m_device->EnergyModel()->GetInitialEnergy() : 100.0;
  if (resEnergy <= 0.0)
  {
    return;
  }

  double now = Simulator::Now().GetSeconds();

  // After initial discovery beacon, suppress redundant periodic beacons when live data/ACK
  // traffic from this node already advertised fresh VbfRouteTag telemetry to neighbors.
  if (m_beaconsSentCount > 0 && (now - m_lastControlOrDataTxTime) < 0.65 * m_beaconInterval)
  {
    m_beaconsDeferredCount++;
    double maxJitter = std::min(0.15 * m_beaconInterval, 0.25 * std::max(1.0, m_neighborExpiry - m_beaconInterval));
    double deferDelay = m_beaconInterval * 0.55 + (m_rand ? m_rand->GetValue(0.1, std::max(0.2, maxJitter)) : 0.2);
    m_beaconEvent = Simulator::Schedule(Seconds(deferDelay), &AquaSimVBF::SendNeighborBeacon, this);
    return;
  }

  // Defer if half-duplex transceiver is actively transmitting/receiving
  if (m_beaconsSentCount > 0 && m_device->GetTransmissionStatus() != NIDLE)
  {
    m_beaconsDeferredCount++;
    double retryDelay = 0.18 + (m_rand ? m_rand->GetValue(0.0, 0.18) : 0.05);
    m_beaconEvent = Simulator::Schedule(Seconds(retryDelay), &AquaSimVBF::SendNeighborBeacon, this);
    return;
  }

  AquaSimAddress myAddr = AquaSimAddress::ConvertFrom(m_device->GetAddress());
  Vector myPos = m_device->GetPosition();
  double txRange = m_device->GetPhy() ? m_device->GetPhy()->GetTransRange() : 250.0;

  Ptr<Packet> beacon = Create<Packet>(24);
  VBHeader vbh;
  vbh.SetMessType(AS_DATA);
  vbh.SetSenderAddr(myAddr);
  vbh.SetForwardAddr(myAddr);
  vbh.SetTargetAddr(AquaSimAddress::GetBroadcast());
  vbh.SetPkNum(0);
  vbh.SetExtraInfo_f(myPos);

  AquaSimHeader ash;
  ash.SetDirection(AquaSimHeader::DOWN);
  ash.SetNumForwards(1);
  ash.SetSAddr(myAddr);
  ash.SetDAddr(AquaSimAddress::GetBroadcast());
  ash.SetNextHop(AquaSimAddress::GetBroadcast());
  ash.SetTimeStamp(Simulator::Now());
  ash.SetSize(24);

  beacon->AddHeader(vbh);
  beacon->AddHeader(ash);

  AquaSimPtTag ptag;
  ptag.SetPacketType(AquaSimPtTag::PT_UWVB);
  beacon->AddPacketTag(ptag);

  VbfRouteTag rtag;
  rtag.SetBeaconFlag(1);
  rtag.SetSenderPos(myPos);
  rtag.SetSenderEnergy(resEnergy);
  rtag.SetSenderInitEnergy(initEnergy);
  rtag.SetSenderTxRange(txRange);
  beacon->AddPacketTag(rtag);

  m_beaconsSentCount++;
  SendDown(beacon, AquaSimAddress::GetBroadcast(), Seconds(0));

  // Desynchronize subsequent beacon phases from periodic CBR clocks while staying well inside NeighborExpiry
  double span = std::min(0.15 * m_beaconInterval, std::max(0.2, 0.35 * (m_neighborExpiry - m_beaconInterval)));
  double nextDelay = m_beaconInterval + (m_rand ? m_rand->GetValue(-span, span) : 0.0);
  nextDelay = std::max(1.0, std::min(nextDelay, 0.85 * m_neighborExpiry));
  m_beaconEvent = Simulator::Schedule(Seconds(nextDelay), &AquaSimVBF::SendNeighborBeacon, this);
}

bool
AquaSimVBF::CheckAndRecordSeenData(AquaSimAddress senderAddr, uint32_t pkNum)
{
  double now = Simulator::Now().GetSeconds();
  while (!m_seenDataOrder.empty() && (now - m_seenDataOrder.front().first) > m_dupCacheTtl)
  {
    auto oldEntry = m_seenDataOrder.front();
    m_seenDataOrder.pop_front();
    auto mapIt = m_seenDataPkts.find(oldEntry.second);
    if (mapIt != m_seenDataPkts.end() && mapIt->second == oldEntry.first)
    {
      m_seenDataPkts.erase(mapIt);
    }
  }

  hash_entry key = std::make_pair(senderAddr, pkNum);
  if (m_seenDataPkts.find(key) != m_seenDataPkts.end())
  {
    return true;
  }

  while (m_dupCacheMaxEntries > 0 && m_seenDataPkts.size() >= m_dupCacheMaxEntries && !m_seenDataOrder.empty())
  {
    auto oldest = m_seenDataOrder.front();
    m_seenDataOrder.pop_front();
    auto mapIt = m_seenDataPkts.find(oldest.second);
    if (mapIt != m_seenDataPkts.end() && mapIt->second == oldest.first)
    {
      m_seenDataPkts.erase(mapIt);
    }
  }

  m_seenDataPkts[key] = now;
  m_seenDataOrder.push_back(std::make_pair(now, key));
  return false;
}

void
AquaSimVBF::UpdateNeighborObservation(
    AquaSimAddress addr,
    Vector pos,
    double resEnergy,
    double initEnergy,
    double txRange,
    NeighborObsType obsType)
{
  if (!m_device || addr == AquaSimAddress::GetBroadcast() || addr == AquaSimAddress::ConvertFrom(m_device->GetAddress()))
  {
    return;
  }
  double now = Simulator::Now().GetSeconds();
  uint16_t id = addr.GetAsInt();
  uint16_t ownId = AquaSimAddress::ConvertFrom(m_device->GetAddress()).GetAsInt();
  bool isNew = (m_neighborTable.find(id) == m_neighborTable.end());
  NeighborEntry &entry = m_neighborTable[id];
  if (isNew)
  {
    entry.addr = addr;
    entry.linkQualityEWMA = 0.85;
    entry.ackSuccessCount = 0;
    entry.ackTimeoutCount = 0;
    entry.consecutiveTimeouts = 0;
    entry.isFailed = false;
    entry.blacklistedUntil = 0.0;
    entry.healthState = NEIGHBOR_HEALTHY;
    entry.recoveryBeaconCount = 0;
    entry.recoveryCommCount = 0;
    entry.lastBeaconCountedTime = -100.0;
    entry.lastDataOrAckTime = (obsType != OBS_BEACON) ? now : -100.0;
  }
  else
  {
    entry.addr = addr;
    if (obsType != OBS_BEACON)
    {
      entry.lastDataOrAckTime = now;
    }

    if (entry.healthState == NEIGHBOR_FAILED || entry.healthState == NEIGHBOR_RECOVERING || entry.isFailed)
    {
      // Require verified multi-observation recovery before clearing failed status.
      // A single beacon alone MUST NOT clear a failed link.
      if (obsType == OBS_BEACON)
      {
        if (now >= entry.blacklistedUntil &&
            (now - entry.lastBeaconCountedTime) >= 0.45 * m_beaconInterval)
        {
          entry.lastBeaconCountedTime = now;
          entry.recoveryBeaconCount++;
          entry.healthState = NEIGHBOR_RECOVERING;
          entry.linkQualityEWMA = std::min(1.0, 0.90 * entry.linkQualityEWMA + 0.10 * 0.8);
          if (entry.recoveryBeaconCount >= m_recoveryBeaconThreshold)
          {
            entry.healthState = NEIGHBOR_HEALTHY;
            entry.isFailed = false;
            entry.consecutiveTimeouts = 0;
            entry.blacklistedUntil = 0.0;
            entry.recoveryBeaconCount = 0;
            entry.recoveryCommCount = 0;
            entry.linkQualityEWMA = std::max(0.55, entry.linkQualityEWMA);
            m_neighborRecoveryCount++;
            std::cout << "[NEIGHBOR-RECOVERED] Time=" << now
                      << " Node=" << ownId
                      << " Neighbor=" << id
                      << " Reason=ConsecutiveBeacons"
                      << std::endl;
          }
          else
          {
            std::cout << "[NEIGHBOR-RECOVERING] Time=" << now
                      << " Node=" << ownId
                      << " Neighbor=" << id
                      << " Beacons=" << entry.recoveryBeaconCount
                      << "/" << m_recoveryBeaconThreshold
                      << std::endl;
          }
        }
      }
      else
      {
        // Real data forwarding or ACK observation provides direct communication evidence
        entry.recoveryCommCount++;
        entry.healthState = NEIGHBOR_RECOVERING;
        entry.linkQualityEWMA = std::min(1.0, 0.85 * entry.linkQualityEWMA + 0.15 * 1.0);
        if (entry.recoveryCommCount >= m_recoveryCommThreshold)
        {
          entry.healthState = NEIGHBOR_HEALTHY;
          entry.isFailed = false;
          entry.consecutiveTimeouts = 0;
          entry.blacklistedUntil = 0.0;
          entry.recoveryBeaconCount = 0;
          entry.recoveryCommCount = 0;
          entry.linkQualityEWMA = std::max(0.60, entry.linkQualityEWMA);
          m_neighborRecoveryCount++;
          std::cout << "[NEIGHBOR-RECOVERED] Time=" << now
                    << " Node=" << ownId
                    << " Neighbor=" << id
                    << " Reason=CommEvidence"
                    << std::endl;
        }
      }
    }
    else if (entry.healthState == NEIGHBOR_SUSPECT)
    {
      if (obsType == OBS_BEACON)
      {
        // Beacons refresh metadata for a suspect neighbor without masking pending timeouts
        entry.linkQualityEWMA = std::min(1.0, 0.92 * entry.linkQualityEWMA + 0.08 * 0.7);
      }
      else
      {
        // Live data forwarding / ACK from a suspect neighbor confirms link operational health
        entry.consecutiveTimeouts = 0;
        entry.healthState = NEIGHBOR_HEALTHY;
        entry.isFailed = false;
        entry.blacklistedUntil = 0.0;
        entry.linkQualityEWMA = std::min(1.0, 0.80 * entry.linkQualityEWMA + 0.20 * 1.0);
      }
    }
    else
    {
      entry.healthState = NEIGHBOR_HEALTHY;
      entry.isFailed = false;
      entry.linkQualityEWMA = std::min(1.0, 0.85 * entry.linkQualityEWMA + 0.15 * 1.0);
    }
  }
  entry.position = pos;
  entry.residualEnergy = resEnergy;
  entry.initialEnergy = (initEnergy > 0.0) ? initEnergy : 100.0;
  entry.txRange = (txRange > 0.0) ? txRange : 250.0;
  entry.lastHeardTime = now;
}

void
AquaSimVBF::ProcessNeighborBeacon(Ptr<Packet> packet, const VbfRouteTag &rtag)
{
  AquaSimHeader ash;
  VBHeader vbh;
  packet->RemoveHeader(ash);
  packet->RemoveHeader(vbh);

  UpdateNeighborObservation(
      vbh.GetForwardAddr(),
      rtag.GetSenderPos(),
      rtag.GetSenderEnergy(),
      rtag.GetSenderInitEnergy(),
      rtag.GetSenderTxRange(),
      OBS_BEACON);

  packet = 0;
}

double
AquaSimVBF::PointToSegmentDistance(Vector p, Vector a, Vector b) const
{
  double vx = b.x - a.x;
  double vy = b.y - a.y;
  double vz = b.z - a.z;
  double wx = p.x - a.x;
  double wy = p.y - a.y;
  double wz = p.z - a.z;

  double lenSq = vx * vx + vy * vy + vz * vz;
  if (lenSq <= 1e-9)
  {
    return std::sqrt(wx * wx + wy * wy + wz * wz);
  }
  double t = (wx * vx + wy * vy + wz * vz) / lenSq;
  t = std::max(0.0, std::min(1.0, t));
  double px = a.x + t * vx;
  double py = a.y + t * vy;
  double pz = a.z + t * vz;
  double dx = p.x - px;
  double dy = p.y - py;
  double dz = p.z - pz;
  return std::sqrt(dx * dx + dy * dy + dz * dz);
}

int
AquaSimVBF::ComputeCandidateState(const CandidateEval &cand) const
{
  int energyTier = (cand.energyScore < 0.35) ? 0 : ((cand.energyScore < 0.70) ? 1 : 2);
  int progTier = (cand.progressScore < 0.45) ? 0 : 1;
  int linkTier = (cand.linkScore < 0.65) ? 0 : 1;
  int eligTier = (cand.rangeScore >= 0.60 && cand.eligScore >= 0.55) ? 1 : 0;
  return (energyTier * 8) + (progTier * 4) + (linkTier * 2) + eligTier;
}

std::vector<AquaSimVBF::CandidateEval>
AquaSimVBF::DiscoverAndEvaluateCandidates(
    AquaSimAddress ownAddr,
    Vector myPos,
    double myTxRange,
    VBHeader &vbh,
    const VbfRouteTag &rtag,
    AquaSimAddress avoidedAddr,
    bool isRecovery)
{
  std::vector<CandidateEval> inPipeCandidates;
  std::vector<CandidateEval> expandedCandidates;

  double now = Simulator::Now().GetSeconds();
  uint16_t ownId = ownAddr.GetAsInt();
  AquaSimAddress targetAddr = vbh.GetTargetAddr();
  AquaSimAddress senderAddr = vbh.GetSenderAddr();
  AquaSimAddress prevFwdAddr = vbh.GetForwardAddr();

  Vector targetPos = vbh.GetExtraInfo().t;
  if (targetPos.x == 0.0 && targetPos.y == 0.0 && targetPos.z == 0.0)
  {
    targetPos = m_targetPos;
  }
  Vector lineStart = isRecovery ? myPos : vbh.GetOriginalSource();
  double myDistToSink = CalculateDistance(myPos, targetPos);
  double strictWidth = (m_width > 0.0) ? m_width : 100.0;
  double recoveryWidth = std::max(strictWidth * 2.5, myTxRange);

  for (const auto &kv : m_neighborTable)
  {
    const NeighborEntry &nb = kv.second;
    uint16_t candId = nb.addr.GetAsInt();
    double distToNode = CalculateDistance(myPos, nb.position);
    double effectiveRange = (nb.txRange > 0.0) ? std::min(myTxRange, nb.txRange) : myTxRange;

    if (nb.addr == ownAddr)
    {
      continue;
    }
    if ((nb.addr == senderAddr || nb.addr == prevFwdAddr) && nb.addr != targetAddr)
    {
      continue;
    }
    if (rtag.HasVisited(candId))
    {
      std::cout << "[CANDIDATE-EXCLUDE] Time=" << now << " Node=" << ownId
                << " Packet=" << vbh.GetPkNum() << " Candidate=" << candId
                << " Reason=VISITED" << std::endl;
      continue;
    }
    if (avoidedAddr != AquaSimAddress::GetBroadcast() && nb.addr == avoidedAddr)
    {
      std::cout << "[CANDIDATE-EXCLUDE] Time=" << now << " Node=" << ownId
                << " Packet=" << vbh.GetPkNum() << " Candidate=" << candId
                << " Reason=FAILED" << std::endl;
      continue;
    }
    if (nb.healthState == NEIGHBOR_RECOVERING)
    {
      std::cout << "[CANDIDATE-EXCLUDE] Time=" << now << " Node=" << ownId
                << " Packet=" << vbh.GetPkNum() << " Candidate=" << candId
                << " Reason=RECOVERING" << std::endl;
      continue;
    }
    if (nb.isFailed || nb.healthState == NEIGHBOR_FAILED ||
        now < nb.blacklistedUntil || nb.consecutiveTimeouts >= m_faultThreshold)
    {
      std::cout << "[CANDIDATE-EXCLUDE] Time=" << now << " Node=" << ownId
                << " Packet=" << vbh.GetPkNum() << " Candidate=" << candId
                << " Reason=FAILED" << std::endl;
      continue;
    }
    if (nb.residualEnergy <= m_minResidualEnergy || (now - nb.lastHeardTime) > m_neighborExpiry)
    {
      std::cout << "[CANDIDATE-EXCLUDE] Time=" << now << " Node=" << ownId
                << " Packet=" << vbh.GetPkNum() << " Candidate=" << candId
                << " Reason=UNAVAILABLE" << std::endl;
      continue;
    }
    if (distToNode > effectiveRange)
    {
      std::cout << "[CANDIDATE-EXCLUDE] Time=" << now << " Node=" << ownId
                << " Packet=" << vbh.GetPkNum() << " Candidate=" << candId
                << " Reason=OUT_OF_RANGE dist=" << distToNode << std::endl;
      continue;
    }

    double candDistToSink = (nb.addr == targetAddr) ? 0.0 : CalculateDistance(nb.position, targetPos);
    double progress = myDistToSink - candDistToSink;
    if (nb.addr != targetAddr && progress <= 0.0)
    {
      std::cout << "[CANDIDATE-EXCLUDE] Time=" << now << " Node=" << ownId
                << " Packet=" << vbh.GetPkNum() << " Candidate=" << candId
                << " Reason=NO_PROGRESS progress=" << progress << std::endl;
      continue;
    }

    double proj = (nb.addr == targetAddr) ? 0.0 : PointToSegmentDistance(nb.position, lineStart, targetPos);
    bool inStrictPipe = (nb.addr == targetAddr || proj <= strictWidth);
    bool inRecoveryPipe = (nb.addr == targetAddr || proj <= recoveryWidth);
    if (!inRecoveryPipe)
    {
      std::cout << "[CANDIDATE-EXCLUDE] Time=" << now << " Node=" << ownId
                << " Packet=" << vbh.GetPkNum() << " Candidate=" << candId
                << " Reason=OUT_OF_PIPE proj=" << proj << std::endl;
      continue;
    }

    CandidateEval eval;
    eval.addr = nb.addr;
    eval.distToNode = distToNode;
    eval.distToSink = candDistToSink;
    eval.progress = progress;
    eval.progressScore = (nb.addr == targetAddr)
        ? 1.0
        : std::max(0.0, std::min(1.0, progress / std::max(1.0, effectiveRange)));
    eval.energyScore = std::max(0.0, std::min(1.0, nb.residualEnergy / std::max(1.0, nb.initialEnergy)));
    eval.linkScore = std::max(0.0, std::min(1.0, nb.linkQualityEWMA));
    double rangeRatio = distToNode / std::max(1.0, effectiveRange);
    eval.rangeScore = std::max(0.1, std::min(1.0, 1.0 - 0.5 * std::max(0.0, rangeRatio - 0.60) / 0.40));
    if (nb.addr == targetAddr)
    {
      eval.eligScore = 1.0;
    }
    else if (inStrictPipe)
    {
      eval.eligScore = (0.6 + 0.4 * (1.0 - proj / strictWidth)) / (1.0 + 0.5 * static_cast<double>(nb.consecutiveTimeouts));
    }
    else
    {
      double extraFrac = std::min(1.0, (proj - strictWidth) / std::max(1.0, recoveryWidth - strictWidth));
      eval.eligScore = std::max(0.15, 0.5 * (1.0 - extraFrac)) / (1.0 + 0.5 * static_cast<double>(nb.consecutiveTimeouts));
    }

    // Balanced multi-criteria utility: never assumes smallest distance to sink alone wins
    eval.compositeScore =
        (0.25 * eval.progressScore) +
        (0.25 * eval.energyScore) +
        (0.25 * eval.linkScore) +
        (0.10 * eval.rangeScore) +
        (0.15 * eval.eligScore);

    eval.candState = ComputeCandidateState(eval);
    // Learned part: this node's own Q-value for sending to this neighbour.
    // The sink is always the best possible next hop (direct delivery).
    // Q is squashed to 0..1 so it can be mixed with the 0..1 heuristic score:
    //   rlNorm = (tanh(Q/30) + 1) / 2     (Q=0 -> 0.5, Q=+30 -> 0.88, Q=-20 -> 0.21)
    //   total  = (1 - w) * heuristic + w * rlNorm
    eval.qValue = m_neighborQ[candId];
    {
      double rlNorm = (nb.addr == targetAddr) ? 1.0 : 0.5 * (std::tanh(eval.qValue / 30.0) + 1.0);
      eval.rlTotalScore = m_enableRlSelection
          ? ((1.0 - m_rlWeight) * eval.compositeScore + m_rlWeight * rlNorm)
          : eval.compositeScore;
    }

    if (inStrictPipe)
    {
      inPipeCandidates.push_back(eval);
    }
    else
    {
      expandedCandidates.push_back(eval);
    }
  }

  // All forward-progress neighbours compete. Being inside the VBF pipe is not a hard
  // filter any more; it is one heuristic factor (eligScore: in-pipe 0.6..1.0, outside <= 0.5).
  // This lets the learned Q-value steer traffic away from a neighbour that proved
  // unreliable, even before the routing rules declare it failed.
  std::vector<CandidateEval> selectedSet = inPipeCandidates;
  selectedSet.insert(selectedSet.end(), expandedCandidates.begin(), expandedCandidates.end());
  m_candidatesEvaluatedTotal += static_cast<uint32_t>(selectedSet.size());

  for (const auto &c : selectedSet)
  {
    std::cout << "[CANDIDATE-EVAL] Time=" << now
              << " Node=" << ownId
              << " Packet=" << vbh.GetPkNum()
              << " Candidate=" << c.addr.GetAsInt()
              << " DistToNode=" << c.distToNode
              << " DistToSink=" << c.distToSink
              << " ProgressScore=" << c.progressScore
              << " EnergyScore=" << c.energyScore
              << " LinkScore=" << c.linkScore
              << " RangeScore=" << c.rangeScore
              << " EligScore=" << c.eligScore
              << " Composite=" << c.compositeScore
              << " CandState=" << c.candState
              << " QVal=" << c.qValue
              << " RLWeight=" << m_rlWeight
              << " RLScore=" << c.rlTotalScore
              << std::endl;
  }

  return selectedSet;
}

AquaSimVBF::CandidateEval
AquaSimVBF::SelectCandidateRL(
    const std::vector<CandidateEval> &candidates,
    int ownId,
    uint32_t pkNum,
    bool isRecovery)
{
  size_t bestIdx = 0;
  size_t closestIdx = 0;
  for (size_t i = 1; i < candidates.size(); ++i)
  {
    if (candidates[i].rlTotalScore > candidates[bestIdx].rlTotalScore)
    {
      bestIdx = i;
    }
    if (candidates[i].distToSink < candidates[closestIdx].distToSink)
    {
      closestIdx = i;
    }
  }

  // Allow RL epsilon-exploration across multi-hop alternatives when multiple exist
  // (avoid exploring away from a directly reachable sink candidate)
  size_t chosenIdx = bestIdx;
  bool directSinkAvailable = (candidates[bestIdx].distToSink == 0.0);
  // Exploration only while training (continuous learning). A frozen / trained agent is purely greedy.
  bool explored = false;
  if (m_enableRlSelection && m_enableContinuousLearning && candidates.size() > 1 && !directSinkAvailable && m_rand && m_rand->GetValue(0.0, 1.0) < m_epsilon)
  {
    explored = true;
    uint32_t randIdx = m_rand->GetInteger(0, static_cast<uint32_t>(candidates.size() - 1));
    chosenIdx = static_cast<size_t>(randIdx);
  }

  const CandidateEval &chosen = candidates[chosenIdx];
  const CandidateEval &closest = candidates[closestIdx];

  std::cout << "[RL-CANDIDATE-SELECT] Time=" << Simulator::Now().GetSeconds()
            << " Node=" << ownId
            << " Packet=" << pkNum
            << " Mode=" << (isRecovery ? "RECOVERY" : "NORMAL")
            << " CandidatesEvaluated=" << candidates.size()
            << " Selected=" << chosen.addr.GetAsInt()
            << " RLWeight=" << m_rlWeight
            << " SelectedRLScore=" << chosen.rlTotalScore
            << " ClosestToSink=" << closest.addr.GetAsInt()
            << " ClosestDist=" << closest.distToSink
            << " ClosestRLScore=" << closest.rlTotalScore
            << " Explored=" << (explored ? 1 : 0)
            << " SelectedQ=" << chosen.qValue
            << " SelectedHeuristic=" << chosen.compositeScore
            << std::endl;

  return chosen;
}

void
AquaSimVBF::HandleSelfHealingData(Ptr<Packet> pkt)
{
  AquaSimHeader ash;
  VBHeader vbh;
  pkt->RemoveHeader(ash);
  pkt->PeekHeader(vbh);
  pkt->AddHeader(ash);

  AquaSimAddress ownAddr = AquaSimAddress::ConvertFrom(GetNetDevice()->GetAddress());
  int ownId = ownAddr.GetAsInt();
  uint32_t pkNum = vbh.GetPkNum();

  if (ownAddr == vbh.GetTargetAddr())
  {
    SendRLFeedback(vbh.GetForwardAddr(), pkNum, 2);
    DataForSink(pkt);
    return;
  }

  VbfRouteTag rtag;
  bool hasTag = pkt->PeekPacketTag(rtag);
  if (hasTag)
  {
    pkt->RemovePacketTag(rtag);
  }

  bool isOriginator = (ownAddr == vbh.GetSenderAddr());
  if (!isOriginator && rtag.HasVisited(static_cast<uint16_t>(ownId)))
  {
    pkt = 0;
    return;
  }

  CleanupCompletedExperiences();
  auto experienceKey = std::make_pair(ownId, pkNum);
  if (m_completedExperiences.find(experienceKey) != m_completedExperiences.end() ||
      m_rlExperiences.find(experienceKey) != m_rlExperiences.end())
  {
    m_recreatedExperiencesBlocked++;
    pkt = 0;
    return;
  }

  if (!isOriginator)
  {
    // Confirm 1-hop reception to upstream forwarder before selecting next relay
    SendRLFeedback(vbh.GetForwardAddr(), pkNum, 1);
  }

  rtag.AddVisited(static_cast<uint16_t>(ownId));
  Vector myPos = GetNetDevice()->GetPosition();
  double myTxRange = GetNetDevice()->GetPhy() ? GetNetDevice()->GetPhy()->GetTransRange() : 250.0;
  double residualEnergy = GetNetDevice()->EnergyModel() ? GetNetDevice()->EnergyModel()->GetEnergy() : 100.0;
  AquaSimAddress avoidedAddr = (rtag.GetAvoidedNeighbor() != VbfRouteTag::UNSET_ADDR)
      ? AquaSimAddress(rtag.GetAvoidedNeighbor())
      : AquaSimAddress::GetBroadcast();
  bool isRecovery = (rtag.GetRecoveryFlag() != 0);

  std::vector<CandidateEval> candidates = DiscoverAndEvaluateCandidates(
      ownAddr, myPos, myTxRange, vbh, rtag, avoidedAddr, isRecovery);

  if (candidates.empty())
  {
    m_recoveryFailuresCount++;
    int failState = GetRLState(residualEnergy, 0.0);
    RecordEnvironmentalReward(failState, RL_AVOID, -10.0, failState);
    std::cout << "[RECOVERY-FAILED] Time=" << Simulator::Now().GetSeconds()
              << " Node=" << ownId
              << " Packet=" << pkNum
              << " Avoided=" << rtag.GetAvoidedNeighbor()
              << " VisitedCount=" << static_cast<uint32_t>(rtag.GetVisitedCount())
              << " Reason=NoEligibleCandidate"
              << " RecoveryFailures=" << m_recoveryFailuresCount
              << std::endl;
    m_completedExperiences[experienceKey] = Simulator::Now();
    pkt = 0;
    return;
  }

  CandidateEval chosen = SelectCandidateRL(candidates, ownId, pkNum, isRecovery);
  rtag.SetDesignatedNextHop(chosen.addr.GetAsInt());
  pkt->AddPacketTag(rtag);

  int rlState = GetRLState(residualEnergy, chosen.progress);
  m_rlExperiences[experienceKey] = RLExperience{
      rlState,
      RL_FORWARD,
      chosen.progress,
      residualEnergy,
      chosen.addr,
      chosen.candState,
      pkt->Copy(),
      0,
      Simulator::Now().GetSeconds()
  };

  m_ackTimeoutEvents[experienceKey] = Simulator::Schedule(
      Seconds(m_ackTimeout),
      &AquaSimVBF::AckTimeout,
      this,
      ownId,
      pkNum);

  double txDelay = isOriginator
      ? (m_rand ? m_rand->GetValue(0.0, 0.015) : 0.0)
      : (0.11 + (m_rand ? m_rand->GetValue(0.0, 0.03) : 0.01));

  MACprepare(pkt);
  MACsend(pkt, txDelay);
}

void
AquaSimVBF::AttemptLocalRecovery(
    Ptr<Packet> savedPkt,
    int nodeId,
    uint32_t packetId,
    AquaSimAddress failedNeighbor,
    uint8_t nextRetryCount)
{
  if (!savedPkt || !m_device)
  {
    return;
  }

  AquaSimHeader ash;
  VBHeader vbh;
  savedPkt->RemoveHeader(ash);
  savedPkt->PeekHeader(vbh);
  savedPkt->AddHeader(ash);

  AquaSimAddress ownAddr = AquaSimAddress::ConvertFrom(m_device->GetAddress());
  Vector myPos = m_device->GetPosition();
  double myTxRange = m_device->GetPhy() ? m_device->GetPhy()->GetTransRange() : 250.0;
  double residualEnergy = m_device->EnergyModel() ? m_device->EnergyModel()->GetEnergy() : 100.0;

  VbfRouteTag rtag;
  if (savedPkt->PeekPacketTag(rtag))
  {
    savedPkt->RemovePacketTag(rtag);
  }
  rtag.SetRecoveryFlag(1);
  rtag.SetAvoidedNeighbor(failedNeighbor.GetAsInt());
  rtag.AddVisited(static_cast<uint16_t>(nodeId));

  std::vector<CandidateEval> candidates = DiscoverAndEvaluateCandidates(
      ownAddr, myPos, myTxRange, vbh, rtag, failedNeighbor, true);

  bool transientSameLinkRetry = false;
  if (candidates.empty())
  {
    auto nbIt = m_neighborTable.find(failedNeighbor.GetAsInt());
    if (nbIt != m_neighborTable.end() &&
        !nbIt->second.isFailed &&
        nbIt->second.healthState != NEIGHBOR_FAILED &&
        nbIt->second.healthState != NEIGHBOR_RECOVERING &&
        nbIt->second.consecutiveTimeouts < m_faultThreshold &&
        Simulator::Now().GetSeconds() >= nbIt->second.blacklistedUntil)
    {
      // Single-bottleneck transient collision retry: neighbor has not reached FaultThreshold yet
      candidates = DiscoverAndEvaluateCandidates(
          ownAddr, myPos, myTxRange, vbh, rtag, AquaSimAddress::GetBroadcast(), true);
      transientSameLinkRetry = !candidates.empty();
    }
  }

  auto experienceKey = std::make_pair(nodeId, packetId);
  if (candidates.empty())
  {
    m_recoveryFailuresCount++;
    int failState = GetRLState(residualEnergy, 0.0);
    RecordEnvironmentalReward(failState, RL_AVOID, -10.0, failState);
    std::cout << "[RECOVERY-FAILED] Time=" << Simulator::Now().GetSeconds()
              << " Node=" << nodeId
              << " Packet=" << packetId
              << " FailedNeighbor=" << failedNeighbor.GetAsInt()
              << " VisitedCount=" << static_cast<uint32_t>(rtag.GetVisitedCount())
              << " Reason=NoEligibleCandidate"
              << " RecoveryFailures=" << m_recoveryFailuresCount
              << std::endl;
    m_completedExperiences[experienceKey] = Simulator::Now();
    savedPkt = 0;
    return;
  }

  CandidateEval alt = SelectCandidateRL(candidates, nodeId, packetId, true);
  rtag.SetDesignatedNextHop(alt.addr.GetAsInt());
  savedPkt->AddPacketTag(rtag);

  if (transientSameLinkRetry && alt.addr == failedNeighbor)
  {
    std::cout << "[LINK-TRANSIENT-RETRY] Time=" << Simulator::Now().GetSeconds()
              << " Node=" << nodeId
              << " Packet=" << packetId
              << " NextHop=" << alt.addr.GetAsInt()
              << std::endl;
  }
  else
  {
    m_recoverySuccessCount++;
    std::cout << "[SELF-HEAL-REROUTE] Time=" << Simulator::Now().GetSeconds()
              << " Node=" << nodeId
              << " Packet=" << packetId
              << " FailedNeighbor=" << failedNeighbor.GetAsInt()
              << " EvaluatedRemaining=" << candidates.size()
              << " NewNextHop=" << alt.addr.GetAsInt()
              << " AltRLScore=" << alt.rlTotalScore
              << std::endl;
  }

  int rlState = GetRLState(residualEnergy, alt.progress);
  m_rlExperiences[experienceKey] = RLExperience{
      rlState,
      RL_FORWARD,
      alt.progress,
      residualEnergy,
      alt.addr,
      alt.candState,
      0,
      nextRetryCount,
      Simulator::Now().GetSeconds()
  };

  m_ackTimeoutEvents[experienceKey] = Simulator::Schedule(
      Seconds(m_ackTimeout),
      &AquaSimVBF::AckTimeout,
      this,
      nodeId,
      packetId);

  MACprepare(savedPkt);
  MACsend(savedPkt, 0.01);
}


// Some methods for Flooding Entry

/*
   void Vectorbasedforward_Entry::reset()
   {
   clear_agentlist(source);
   clear_agentlist(sink);
   source = NULL;
   sink = NULL;
   }

   void Vectorbasedforward_Entry::clear_agentlist(Agent_List *list)
   {
   Agent_List *cur=list;
   Agent_List *temp = NULL;

   while (cur != NULL) {
   temp = AGENT_NEXT(cur);
   delete cur;
   cur = temp;
   }
   }

 */
