/*
 * Copyright (c) 2020 ETH Zurich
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
 * Author: Simon               2020
 */

#ifndef ARBITER_GS_PRIORITY_DEFLECTION_H
#define ARBITER_GS_PRIORITY_DEFLECTION_H

#include <tuple>
#include <unordered_set>
#include "ns3/arbiter-satnet.h"
#include "ns3/topology-satellite-network.h"
#include "ns3/hash.h"
#include "ns3/abort.h"
#include "ns3/ipv4-header.h"
#include "ns3/udp-header.h"
#include "ns3/tcp-header.h"
#include "ns3/last-deflection-tag.h"
#include "ns3/path-deflection-tag.h"

// ****************************
// ======= Custom Types =======
// ****************************

// type for a next hop tuple, representing (next_node_id, my_if_id, next_if_id)
using NextHopOption = std::tuple<int32_t, int32_t, int32_t>;

// cache types for simplicity 
using CacheKey = std::tuple<uint32_t, uint32_t, uint16_t, uint16_t>;
using CacheValue = std::tuple<int32_t, int32_t, double, ns3::Time>;

// 5-tuple flow identifier (src/dst IP, ports, protocol)
struct FlowKey {
    ns3::Ipv4Address srcIp;
    ns3::Ipv4Address dstIp;
    uint8_t protocol;
    uint16_t srcPort;
    uint16_t dstPort;

    bool operator==(const FlowKey& other) const {
        return srcIp == other.srcIp &&
               dstIp == other.dstIp &&
               protocol == other.protocol &&
               srcPort == other.srcPort &&
               dstPort == other.dstPort;
    }
};

// hash to use FlowKey in unordered_map/set
namespace std {
    template <>
    struct hash<FlowKey> {
        std::size_t operator()(const FlowKey& k) const {
            std::size_t h = 0;
            std::hash<uint32_t> hashIp;
            std::hash<uint8_t> hashProto;
            std::hash<uint16_t> hashPort;

            // Combine each field using a good mixing formula
            h ^= hashIp(k.srcIp.Get()) + 0x9e3779b9 + (h << 6) + (h >> 2);
            h ^= hashIp(k.dstIp.Get()) + 0x9e3779b9 + (h << 6) + (h >> 2);
            h ^= hashProto(k.protocol) + 0x9e3779b9 + (h << 6) + (h >> 2);
            h ^= hashPort(k.srcPort) + 0x9e3779b9 + (h << 6) + (h >> 2);
            h ^= hashPort(k.dstPort) + 0x9e3779b9 + (h << 6) + (h >> 2);

            return h;
        }
    };
}

// hash for the flowkey 4-tuple (src IP, dst IP, src port, dst port)
struct FlowHash {
    std::size_t operator()(const CacheKey& t) const {
        std::size_t h1 = std::hash<uint32_t>{}(std::get<0>(t));
        std::size_t h2 = std::hash<uint32_t>{}(std::get<1>(t));
        std::size_t h3 = std::hash<uint16_t>{}(std::get<2>(t));
        std::size_t h4 = std::hash<uint16_t>{}(std::get<3>(t));

        std::size_t h = h1;
        h ^= h2 + 0x9e3779b9 + (h << 6) + (h >> 2);
        h ^= h3 + 0x9e3779b9 + (h << 6) + (h >> 2);
        h ^= h4 + 0x9e3779b9 + (h << 6) + (h >> 2);
        return h;
    }
};


namespace ns3 {

class ArbiterGSPriorityDeflection : public ArbiterSatnet
{
public:
    // ******************************
    // ====== Public Functions ======
    // ******************************

    static TypeId GetTypeId (void);
    // Constructor for single forward next-hop forwarding state
    ArbiterGSPriorityDeflection(
            Ptr<Node> this_node,
            NodeContainer nodes,
            std::vector<std::vector<NextHopOption>> next_hop_list
    );

    // decide where to forward to
    NextHopOption TopologySatelliteNetworkDecide(
            int32_t source_node_id,
            int32_t target_node_id,
            ns3::Ptr<const ns3::Packet> pkt,
            ns3::Ipv4Header const &ipHeader,
            bool is_socket_request_for_source_ip
    );
    const time_t m_id;
    // Updating of forward state
    // void SetDeflectionState(int32_t target_node_id, int32_t next_node_id, int32_t own_if_id, int32_t next_if_id);
    void SetDeflectionState(int32_t target_node_id, const std::vector<NextHopOption>& next_hops);

    // Static routing table
    std::string StringReprOfForwardingState();

private:
    // *************************************************
    // ====== Private Variables / Data Structures ======
    // *************************************************

    std::vector<std::vector<NextHopOption>> m_next_hop_list; 

    //what percent (GSL fullness) to start/increase deflection at
    typedef enum DeflectionFlags : uint16_t {
        NEVER      = 0,          // 0b000000000000000
        OVER_0     = 1 << 0,     // 0b000000000000001
        OVER_5     = 1 << 1,     // 0b000000000000010
        OVER_10    = 1 << 2,     // 0b000000000000100
        OVER_20    = 1 << 3,     // 0b000000000001000
        OVER_30    = 1 << 4,     // 0b000000000010000
        OVER_40    = 1 << 5,     // 0b000000000100000
        OVER_50    = 1 << 6,     // 0b000000001000000
        OVER_60    = 1 << 7,     // 0b000000010000000
        OVER_70    = 1 << 8,     // 0b000000100000000
        OVER_75    = 1 << 9,     // 0b000001000000000
        OVER_80    = 1 << 10,    // 0b000010000000000
        OVER_85    = 1 << 11,    // 0b000100000000000
        OVER_90    = 1 << 12,    // 0b001000000000000
        OVER_95    = 1 << 13,    // 0b010000000000000
        CRITICAL   = 1 << 14,    // 0b100000000000000
        ALL        = 0xFFFF      // 0b111111111111111
    } DeflectionFlags;

    //flag and its GSL fullness threshold
    struct Checkpoint {
        DeflectionFlags flag;
        double threshold;
    };

    // context for routing a packet
    struct PacketRoutingContext {
            ns3::Ptr<const ns3::Packet> pkt;                // the packet
            const ns3::Ipv4Header& ip_header;               // ip header for the packet
            bool is_request_for_source_ip_no_next_header;   // true if this is a request targeting the source ip
            std::vector<NextHopOption> next_hop_options;    // list of options to forward the packet to
            const int32_t target_node_id;                   // destination node id for this packet
    }; 

    // cache used for per flow deflection
    // (src ip, dst ip, src port, dst port) : [next_if, ttl_limit, queue_fullness, experiation time] 
    std::unordered_map<CacheKey, CacheValue, FlowHash> m_cache; 

    // map of target ground station to weights for nodes to deflection to
    std::unordered_map<int32_t, std::unordered_map<int32_t, double>> m_weights;
    
    // how long until the cache will clear itself
    Time m_refresh_time;    

    // each maps a target ground station to some timer
    std::unordered_map<int32_t, Time> m_weight_decay_timer; 

    // each maps a target ground station to some timer
    std::unordered_map<int32_t, Time> m_weight_bump_timer; 
    // each maps a target ground station to some timer
    Time m_path_time; 
    std::vector<int32_t> m_path_lengths; 

    void log_paths(PacketRoutingContext ctx);

    // Topology facts that never change during a run, computed once on first use
    // (IsGroundStation / IsFinalHopToGS run for every packet): -1 = not computed yet
    std::vector<int8_t> m_is_ground_station_cache;   // per node id
    std::vector<int8_t> m_own_if_is_gsl_cache;       // per interface id of this node

    
    // ******************************
    // ====== Cache Management ======
    // ******************************

    /**
     * Given some packet and a list of options to forward to, determine where
     * to send the packet based on and while maintaining this nodes cache.
     *
     * @param context       The packet/routing context for this forwarding decision.
     * 
     * @return              The index to forward to, chosen from the forwarding options
     *                      inside of @p context.
     */
    int32_t CacheDecideDeflection(const PacketRoutingContext& context);

    /**
     * Gets the value from a cache, possibly generating a new/recomputing the cache entry.
     *
     * @param context       The packet/routing context for this forwarding decision. 
     * @param key           The key of this packets flow in cache.
     * 
     * @return              The index to forward to, chosen from the forwarding options
     *                      inside of @p context
     */
    int32_t GetCacheValue(const PacketRoutingContext& context, CacheKey key);

    /**
     * If too many deflections have occured or the TTL is now 1, this packet is marked urgent.
     * When urgent, the arbiter decides wether to forward directly to its ground station or to drop
     * the packet.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     * @param key           The key of this packets flow in cache.
     * 
     * @return              The index to forward to, chosen from the forwarding options
     *                      inside of @p context.
     */
    int32_t GetUrgentCacheValue(const PacketRoutingContext& context, CacheKey key);

    /**
     * Generates the cache entry given no previous entry exists for this key in our cache.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     * @param key           The key of this packets flow in cache.
     * 
     * @return              The index to forward to, chosen from the forwarding options
     *                      inside of @p context.
     */
    int32_t GetNewCacheValue(const PacketRoutingContext& context, CacheKey key);

    /**
     * Generates the cache entry given some entry exists for this key in our cache.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     * @param key           The key of this packets flow in cache.
     * 
     * @return              The index to forward to, chosen from the forwarding options
     *                      inside of @p context.
     */
    int32_t GetUsedCacheValue(const PacketRoutingContext& context, CacheKey key);


    // ***********************************
    // ====== Deflection Core Logic ======
    // ***********************************

    /**
     * Given some packet and a list of options to forward to, determine where
     * to send the packet.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     * 
     * @return              The index to forward to, chosen from the forwarding options
     *                      inside of @p context.
     */
    int32_t DecideDeflection(const PacketRoutingContext& context);

    /**
     * Generates the chance to deflect.
     *
     * @param filled        How filled the netdevice queue is.
     * @param passed_cp     How many checkpoints have been passed.
     * 
     * @return              A [0,1] double representing our percent 
     *                      chance of deflection.
     */
    double GetChanceDeflected(double filled, int passed_cp);

    /**
     * Creates a new context object where forwarding table is updated to not include deflections we have 
     * already done.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     * 
     * @return              A 3-tuple which contrains:
     *                          The new context which contains the new forwarding table,
     *                          A vector mapping indices of new forwarding table to the old one. 
     *                          A vector represeting normalized weights for the new hop list
     */
    std::tuple<PacketRoutingContext, std::vector<size_t>, std::vector<double>>  
    RemoveLastHop(const PacketRoutingContext& context);

    /**
     * Choose where to deflect to.
     *
     * @param context       The packet/routing context for this forwarding decision.
     * @param weights       A vector represeting normalized weights for the next hop list
     * 
     * @return              The index to forward to, chosen from the forwarding options
     *                      inside of @p context.
     */
    int32_t Deflect(const PacketRoutingContext& context, std::vector<double> weights);

    /**
     * Generates a random number ~ N(avrg, sd).
     *
     * @return              The random number.
     */
    double NormalRNG(double avg = 0.5, double sd = 0.15);

    /**
     * In the case some idx below 0 is chosen, perform some special task. (NOT USED/IMPLEMENTED)
     *
     * @param context       The packet/routing context for this forwarding decision.  
     * @param n_if          The idx we are forwarding to.
     * 
     * @return              The 3-tuple representing where we are forwarding to. (next_node_id, my_if_id, next_if_id)
     */
    NextHopOption HandleSpecialIDX(const PacketRoutingContext&context, int32_t n_if);

    // *******************************
    // ====== Weight Management ======
    // *******************************
    
    /**
     * Handle this arbiters weights, creating them if they do not exist and adding/removing them if 
     * needed.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     */
    void HandleWeights(const PacketRoutingContext& context);

    /**
     * Creates a uniform weights map for this arbiter, based on the forwarding table in @p context.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     */
    void CreateWeights(const PacketRoutingContext& context);

    /**
     * Maintains the weights, adding/removing weights if necessary. Ratios are preserved throughout 
     * the process.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     */
    void MaintainWeights(const PacketRoutingContext& context);

    /**
     * Flatten the weights in the vector, moving them all towards being uniform.
     *
     * @param map       A data structure mapping node ids to weights, which represents our likeliehood
     *                  to deflect that node id.
     */
    void Flatten(std::unordered_map<int32_t, double>& map);

    /**
     * Check if any of the weights are for node ids that we last deflected from. If so, bump that weight
     * down.
     *
     * @param context       The packet/routing context for this forwarding decision.  
     */
    void CheckBumpWeights(const PacketRoutingContext& context);

    /**
     * Decreases a specific weight in the given map.
     *
     * @param map           A data structure mapping node ids to weights, which represents our likeliehood
     *                      to deflect that node id.
     * @param node_id       The id of the node we are bumping.
     */
    void BumpDown(std::unordered_map<int32_t, double>& map, int32_t node_id);

    /**
     * Normalizes the weights for some map.
     *
     * @param map       A data structure mapping node ids to weights, which represents our likeliehood
     *                  to deflect that node id.
     */
    void Normalize(std::unordered_map<int32_t, double>& map);

    /**
     * Normalizes the weights for some vector.
     *
     * @param vector        The weights, representing our likeliehood to deflect out of each forwarding
     *                      table entry (excluding the first hop).
     */
    void Normalize(std::vector<double>& vector);

    /**
     * Get the sum of all values in a map
     *
     * @param map       A data structure mapping node ids to weights, which represents our likeliehood
     *                  to deflect that node id.
     */
    double Sum(const std::unordered_map<int32_t, double>& map);

    // ********************************
    // ======= Queue Ultilities =======
    // ********************************

    /**
     * Get the queue for some interface id.
     *
     * @param if_id         The interface id we are dealing with.
     * 
     * @return              The netdevice queue.
     */
    Ptr<Queue<Packet>> GetQueue(int32_t if_id);

    /**
     * Get the ratio that the netdevice queue is filled for some link.
     *
     * @param if_id         The interface id for the link we are dealing with.
     * 
     * @return              The ratio of how filled this link is.
     */
    double GetQueueRatio(int32_t if_id);

    // ********************************
    // ====== Topology Utilities ======
    // ********************************

    /**
     * Checks if the current node is the final hop before arriving at a ground station.
     *
     * @param next_node_id  The id number of default next node to forward to.
     * @param my_if_id      The default interface we would forward through to get to the next node.
     * 
     * @return              True if this is the final stop before a ground station.
     */
    bool IsFinalHopToGS(int32_t next_node_id, int32_t my_if_id);

    /**
     * Checks if some node is a ground station
     *
     * @param node_id       The id number of the node we are checking
     * 
     * @return              True if ground station, else false.
     */
    bool IsGroundStation(int32_t node_id);

    // ***********************************
    // ====== Checkpoint Management ======
    // ***********************************

    /**
     * Given the index of the checkpoint flag we want, returns said flag.
     *
     * @param flag_index    The index of the checkpoint flag we want.
     * 
     * @return              The checkpoint.
     */
    Checkpoint GetCheckpoint(int flag_index);

    /**
     * Counts the number of checkpoints passed.
     *
     * @param filled        How filled the netdevice queue is.
     * 
     * @return              The number of checkpoints passed.
     */
    uint32_t CountPassedCheckpoints(double filled);

    // ***********************************
    // ======= Packet/Flow Helpers =======
    // ***********************************

    /**
     * Initializes the default next hop and validates its routing information.
     *
     * @param next_hops     A vector of next hops options.
     * @param next_node_id  The default next node id.
     * @param my_if_id      The default interface to forward out of.
     * @param next_if_id    The default interface to forward for the next nodes interface.
     * 
     * @return              The checkpoint.
     */
    bool InitializeNextHop(
            const std::vector<NextHopOption> &next_hops,
            int32_t& next_node_id, 
            int32_t& my_if_id,
            int32_t& next_if_id
    );

    /**
     * Gets the source and destination ports for some packet
     *
     * @param context       The packet/routing context for this forwarding decision.
     * 
     * @return              A tuple representing (src port, dst port).
     */
    std::tuple<uint16_t, uint16_t> GetPorts(const PacketRoutingContext& context);

    /**
     * Mark a packet as deflected by this node, and increase the deflection counter.
     *
     * @param pkt           The packet we are dealing with.  
     */
    void MarkPacket(Ptr<const Packet> pkt);

    // *******************************
    // ======= Debug / Logging =======
    // *******************************

    /**
     * Prints out infomation about this nodes cache
     */
    void PrintCache();
    
};

}

#endif // ARBITER_GS_PRIORITY_DEFLECTION_H
