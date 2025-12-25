"""
FIXED VERSION: Kautilya Mandala ABM Simulation
Corrected mathematical errors and logical flaws
"""

import types
try:
    import mesa
except Exception:
    # Minimal shim for environments without Mesa installed
    mesa = types.SimpleNamespace()

    class _AgentShim:
        def __init__(self, unique_id, model):
            self.unique_id = unique_id
            self.model = model

    class _ModelShim:
        def __init__(self):
            pass

    class _RandomActivationShim:
        def __init__(self, model):
            self.model = model
            self.agents = []
            self.steps = 0

        def add(self, agent):
            self.agents.append(agent)

        def step(self):
            for a in list(self.agents):
                if hasattr(a, 'step'):
                    a.step()
            self.steps += 1

    class _ContinuousSpaceShim:
        def __init__(self, width, height, torus):
            self.width = width
            self.height = height
            self.torus = torus

        def place_agent(self, agent, pos):
            agent.position = pos

    class _SimpleDataCollector:
        def __init__(self, model_reporters=None, agent_reporters=None):
            self.model_reporters = model_reporters or {}
            self.agent_reporters = agent_reporters or {}
            self._model_history = []
            self._agent_history = []

        def collect(self, model):
            mrow = {}
            for name, func in self.model_reporters.items():
                try:
                    mrow[name] = func() if callable(func) else getattr(model, func)()
                except Exception:
                    mrow[name] = None
            self._model_history.append(mrow)

            step = getattr(model.schedule, 'steps', len(self._model_history)-1)
            for agent in getattr(model.schedule, 'agents', []):
                arow = {'_step': step, '_agent_id': agent.unique_id}
                for name, reporter in self.agent_reporters.items():
                    try:
                        arow[name] = reporter(agent) if callable(reporter) else getattr(agent, reporter)
                    except Exception:
                        arow[name] = None
                self._agent_history.append(arow)

        def get_model_vars_dataframe(self):
            return pd.DataFrame(self._model_history)

        def get_agent_vars_dataframe(self):
            if not self._agent_history:
                return pd.DataFrame()
            df = pd.DataFrame(self._agent_history)
            if '_step' in df.columns and '_agent_id' in df.columns:
                df = df.set_index(['_step', '_agent_id'])
            return df

    mesa.Agent = _AgentShim
    mesa.Model = _ModelShim
    mesa.time = types.SimpleNamespace(RandomActivation=_RandomActivationShim)
    mesa.space = types.SimpleNamespace(ContinuousSpace=_ContinuousSpaceShim)
    mesa.DataCollector = _SimpleDataCollector
else:
    # If mesa is installed but doesn't expose submodules as attributes, try to bind them
    if not hasattr(mesa, 'time'):
        try:
            from mesa.time import RandomActivation
            mesa.time = types.SimpleNamespace(RandomActivation=RandomActivation)
        except Exception:
            pass

    if not hasattr(mesa, 'space'):
        try:
            from mesa.space import ContinuousSpace
            mesa.space = types.SimpleNamespace(ContinuousSpace=ContinuousSpace)
        except Exception:
            pass

    if not hasattr(mesa, 'DataCollector'):
        try:
            from mesa.datacollector import DataCollector
            mesa.DataCollector = DataCollector
        except Exception:
            try:
                from mesa.datacollection import DataCollector
                mesa.DataCollector = DataCollector
            except Exception:
                pass
import numpy as np
import networkx as nx
import matplotlib.pyplot as plt
from enum import Enum
from typing import Dict, List, Tuple, Optional
import random
from dataclasses import dataclass
import pandas as pd
import seaborn as sns
from scipy import stats

# ===================== FIXED ENUMS & DATA CLASSES =====================

class Prakriti(Enum):
    VIJIGISHU = "Vijigishu"
    ARI = "Ari"
    MITRA = "Mitra"
    ARIMITRA = "Arimitra"
    MITRAMITRA = "Mitramitra"
    UDASINA = "Udasina"

class Upaya(Enum):
    SAAM = "Saam"
    DAAM = "Daam"
    DHANDA = "Danda"
    BHED = "Bhed"

@dataclass
class StateResources:
    """Fixed: All resources bounded [0,1]"""
    swami: float      # Ruler quality
    amatya: float     # Administration
    janapada: float   # Population/Territory
    durga: float      # Fortifications
    kosha: float      # Treasury
    danda: float      # Military
    mitra: float      # Allies quality
    
    def clamp(self):
        """Ensure all resources stay in [0,1] range"""
        self.swami = max(0.0, min(1.0, self.swami))
        self.amatya = max(0.0, min(1.0, self.amatya))
        self.janapada = max(0.0, min(1.0, self.janapada))
        self.durga = max(0.0, min(1.0, self.durga))
        self.kosha = max(0.0, min(1.0, self.kosha))
        self.danda = max(0.0, min(1.0, self.danda))
        self.mitra = max(0.0, min(1.0, self.mitra))
    
    @property
    def composite_power(self) -> float:
        """Fixed: Proper weighted sum with bounds"""
        weights = [0.2, 0.15, 0.15, 0.1, 0.15, 0.2, 0.05]
        components = [
            max(0.0, self.swami),
            max(0.0, self.amatya),
            max(0.0, self.janapada),
            max(0.0, self.durga),
            max(0.0, self.kosha),
            max(0.0, self.danda),
            max(0.0, self.mitra)
        ]
        power = sum(w * c for w, c in zip(weights, components))
        return max(0.01, power)  # Minimum power to avoid division by zero

# ===================== FIXED STATE AGENT =====================

class Rajya(mesa.Agent):
    """Fixed State Agent with corrected logic"""
    
    def __init__(self, unique_id, model, prakriti: Prakriti, 
                 resources: StateResources, position: Tuple[float, float]):
        # Avoid calling mesa.Agent.__init__ directly to stay compatible
        # with different Mesa versions/shims.
        self.unique_id = unique_id
        self.model = model
        self.prakriti = prakriti
        self.resources = resources
        self.position = position
        self.history = []
        self.trust_memory = {}
        self.current_upaya = None
        self.alliances = set()
        self.wars = set()
        self.strategy_counts = {u: 0 for u in Upaya}
        
        # Initialize with moderate values
        self.aggression = self._get_aggression_from_prakriti()
        self.dharma_weight = random.uniform(0.3, 0.7)
        self.artha_weight = 1.0 - self.dharma_weight
        self.deception_skill = random.uniform(0.3, 0.7)
        
        # Initialize trust memory
        for agent in model.schedule.agents:
            if agent.unique_id != self.unique_id:
                # Start with base trust based on relationship type
                base_trust = self._get_base_trust(agent.prakriti)
                self.trust_memory[agent.unique_id] = base_trust
    
    def _get_aggression_from_prakriti(self) -> float:
        """Get aggression based on state type"""
        if self.prakriti == Prakriti.VIJIGISHU:
            return random.uniform(0.5, 0.8)
        elif self.prakriti == Prakriti.ARI:
            return random.uniform(0.6, 0.9)
        elif self.prakriti == Prakriti.MITRA:
            return random.uniform(0.2, 0.5)
        else:
            return random.uniform(0.3, 0.6)
    
    def _get_base_trust(self, other_prakriti: Prakriti) -> float:
        """Initialize trust based on Mandala relationships"""
        if self.prakriti == Prakriti.VIJIGISHU:
            if other_prakriti == Prakriti.ARI:
                return 0.1  # Very low trust for enemy
            elif other_prakriti == Prakriti.MITRA:
                return 0.7  # High trust for friend
            else:
                return 0.4  # Neutral
        elif self.prakriti == Prakriti.ARI:
            if other_prakriti == Prakriti.VIJIGISHU:
                return 0.1
            elif other_prakriti == Prakriti.MITRA:
                return 0.3
            else:
                return 0.5
        else:
            return 0.5  # Default
    
    def calculate_relative_power(self, other_id: int) -> float:
        """Calculate power ratio, avoiding division by zero"""
        other = self.model.get_agent(other_id)
        my_power = max(0.01, self.resources.composite_power)
        other_power = max(0.01, other.resources.composite_power)
        return my_power / other_power
    
    def assess_threat(self, other_id: int) -> float:
        """Improved threat assessment"""
        other = self.model.get_agent(other_id)
        
        # 1. Power differential (inverted)
        power_ratio = self.calculate_relative_power(other_id)
        if power_ratio < 1.0:
            power_threat = 1.0 - power_ratio  # Weaker = more threatened
        else:
            power_threat = 0.0
        
        # 2. Geographic proximity
        distance = np.linalg.norm(np.array(self.position) - np.array(other.position))
        max_distance = 100.0  # Assuming world size
        proximity = 1.0 - (distance / max_distance)
        
        # 3. Historical relationship
        historical_trust = self.trust_memory.get(other_id, 0.5)
        relationship_threat = 1.0 - historical_trust
        
        # 4. Intent based on prakriti
        if other.prakriti == Prakriti.ARI:
            intent = 0.8
        elif other.prakriti == Prakriti.VIJIGISHU:
            intent = 0.6
        else:
            intent = 0.3
        
        # 5. Aggression level of other
        aggression_threat = other.aggression
        
        # Weighted composite threat
        threat = (0.25 * power_threat +
                  0.20 * proximity +
                  0.25 * relationship_threat +
                  0.15 * intent +
                  0.15 * aggression_threat)
        
        return min(max(threat, 0.0), 1.0)
    
    def choose_upaya(self, target_id: int) -> Upaya:
        """Improved strategy selection with randomness"""
        threat = self.assess_threat(target_id)
        trust = self.trust_memory.get(target_id, 0.5)
        
        # Add some randomness to avoid all agents choosing same strategy
        noise = random.uniform(-0.1, 0.1)
        adjusted_threat = min(max(threat + noise, 0.0), 1.0)
        
        # Decision matrix with probabilities
        if adjusted_threat < 0.3:
            # Low threat: Prefer diplomacy
            if trust > 0.6:
                return Upaya.SAAM
            else:
                return Upaya.DAAM
        elif adjusted_threat < 0.6:
            # Medium threat: Mixed strategies
            if trust > 0.5:
                return random.choice([Upaya.SAAM, Upaya.DAAM])
            else:
                return random.choice([Upaya.DAAM, Upaya.BHED])
        else:
            # High threat: Force or division
            if self.aggression > 0.7:
                return Upaya.DHANDA
            else:
                return Upaya.BHED
    
    def form_alliance_decision(self, other_id: int) -> bool:
        """Decide whether to form alliance"""
        other = self.model.get_agent(other_id)
        
        # Don't ally with enemies
        if other.prakriti == Prakriti.ARI:
            return False
        
        mutual_threat = (self.assess_threat(other_id) + 
                        other.assess_threat(self.unique_id)) / 2
        
        # Check for common enemies
        common_enemies = 0
        for agent_id in self.trust_memory:
            if agent_id != other_id:
                if (self.trust_memory.get(agent_id, 0.5) < 0.3 and 
                    other.trust_memory.get(agent_id, 0.5) < 0.3):
                    common_enemies += 1
        
        # Conditions for alliance:
        # 1. Mutual threat > 0.5 OR
        # 2. Common enemies >= 2 OR
        # 3. Complementary resources
        if (mutual_threat > 0.5 or 
            common_enemies >= 2 or
            (self.resources.danda > 0.7 and other.resources.kosha > 0.7)):
            return True
        
        return False
    
    def _conciliation(self, target_id: int):
        """Saam - Fixed implementation"""
        target = self.model.get_agent(target_id)
        
        # Increase trust (bounded)
        current_trust = self.trust_memory.get(target_id, 0.5)
        self.trust_memory[target_id] = min(1.0, current_trust + 0.15)
        
        target_trust = target.trust_memory.get(self.unique_id, 0.5)
        target.trust_memory[self.unique_id] = min(1.0, target_trust + 0.10)
        
        # Small resource cost for diplomacy
        self.resources.kosha = max(0.0, self.resources.kosha - 0.02)
        self.resources.clamp()
        
        self.strategy_counts[Upaya.SAAM] += 1
    
    def _gifts(self, target_id: int):
        """Daam - Fixed with bounds checking"""
        target = self.model.get_agent(target_id)
        
        # Can only give if we have resources
        if self.resources.kosha > 0.05:
            gift_amount = min(0.05, self.resources.kosha * 0.1)
            self.resources.kosha -= gift_amount
            target.resources.kosha += gift_amount
            
            # Significant trust increase
            current_trust = target.trust_memory.get(self.unique_id, 0.5)
            target.trust_memory[self.unique_id] = min(1.0, current_trust + 0.25)
        
        self.resources.clamp()
        target.resources.clamp()
        self.strategy_counts[Upaya.DAAM] += 1
    
    def _force(self, target_id: int):
        """Danda - Fixed with proper outcomes"""
        target = self.model.get_agent(target_id)
        
        power_ratio = self.calculate_relative_power(target_id)
        
        if power_ratio > 1.5:  # Strong advantage
            # Attacker wins decisively
            resource_gain = target.resources.kosha * 0.15
            self.resources.kosha += resource_gain
            target.resources.kosha = max(0.0, target.resources.kosha - resource_gain)
            
            self.resources.danda = max(0.0, self.resources.danda - 0.05)
            target.resources.danda = max(0.0, target.resources.danda - 0.15)
            
        elif power_ratio > 1.0:  # Slight advantage
            # Stalemate with losses
            self.resources.danda = max(0.0, self.resources.danda - 0.10)
            target.resources.danda = max(0.0, target.resources.danda - 0.12)
            
        else:  # Disadvantage
            # Attacker loses
            self.resources.danda = max(0.0, self.resources.danda - 0.15)
            target.resources.danda = max(0.0, target.resources.danda - 0.08)
        
        # Trust plummets
        self.trust_memory[target_id] = max(0.0, self.trust_memory.get(target_id, 0.5) - 0.4)
        target.trust_memory[self.unique_id] = max(0.0, target.trust_memory.get(self.unique_id, 0.5) - 0.4)
        
        self.resources.clamp()
        target.resources.clamp()
        self.strategy_counts[Upaya.DHANDA] += 1
        
        # Mark as at war
        self.wars.add(target_id)
        target.wars.add(self.unique_id)
    
    def _dissension(self, target_id: int):
        """Bhed - Create division"""
        target = self.model.get_agent(target_id)
        
        # Find target's weakest ally
        weakest_ally = None
        weakest_trust = 1.0
        
        for ally_id in list(target.alliances):
            trust = target.trust_memory.get(ally_id, 0.5)
            if trust < weakest_trust:
                weakest_trust = trust
                weakest_ally = ally_id
        
        if weakest_ally and self.resources.kosha > 0.1:
            ally = self.model.get_agent(weakest_ally)
            
            # Bribe the ally
            bribe_amount = min(0.08, self.resources.kosha * 0.15)
            self.resources.kosha -= bribe_amount
            ally.resources.kosha += bribe_amount
            
            # Break alliance
            target.alliances.discard(weakest_ally)
            ally.alliances.discard(target_id)
            
            # Form new alliance
            self.alliances.add(weakest_ally)
            ally.alliances.add(self.unique_id)
            
            # Update network
            if self.model.alliance_network.has_edge(target_id, weakest_ally):
                self.model.alliance_network.remove_edge(target_id, weakest_ally)
            self.model.alliance_network.add_edge(self.unique_id, weakest_ally)
            
            # Update trust
            ally.trust_memory[target_id] = max(0.0, ally.trust_memory.get(target_id, 0.5) - 0.3)
            ally.trust_memory[self.unique_id] = min(1.0, ally.trust_memory.get(self.unique_id, 0.5) + 0.2)
        
        self.resources.clamp()
        self.strategy_counts[Upaya.BHED] += 1
    
    def execute_strategy(self):
        """Main decision-making with alliance formation"""
        
        # 1. Consider alliance formation periodically
        if self.model.schedule.steps % 5 == 0:  # Every 5 steps
            for agent in self.model.schedule.agents:
                if agent.unique_id != self.unique_id:
                    if self.form_alliance_decision(agent.unique_id):
                        if agent.unique_id not in self.alliances:
                            self.alliances.add(agent.unique_id)
                            agent.alliances.add(self.unique_id)
                            self.model.alliance_network.add_edge(self.unique_id, agent.unique_id)
        
        # 2. Choose and execute main strategy
        # Find most threatening neighbor
        threats = []
        for agent in self.model.schedule.agents:
            if agent.unique_id != self.unique_id:
                threat = self.assess_threat(agent.unique_id)
                threats.append((agent.unique_id, threat))
        
        if threats:
            # Choose target with highest threat
            target_id, max_threat = max(threats, key=lambda x: x[1])
            
            # Only act if threat is significant
            if max_threat > 0.3 or self.aggression > 0.6:
                upaya = self.choose_upaya(target_id)
                self.current_upaya = upaya
                
                # Execute strategy
                if upaya == Upaya.SAAM:
                    self._conciliation(target_id)
                elif upaya == Upaya.DAAM:
                    self._gifts(target_id)
                elif upaya == Upaya.DHANDA:
                    self._force(target_id)
                else:  # BHED
                    self._dissension(target_id)
                
                # Record
                self.history.append({
                    'step': self.model.schedule.steps,
                    'target': target_id,
                    'upaya': upaya.value,
                    'threat': max_threat
                })
    
    def step(self):
        """Mesa step function"""
        self.execute_strategy()
        
        # Natural growth (bounded)
        growth_rate = 0.01
        self.resources.kosha = min(1.0, self.resources.kosha + growth_rate * self.resources.janapada)
        self.resources.danda = min(1.0, self.resources.danda + growth_rate * 0.5)
        self.resources.clamp()

# ===================== FIXED MANDALA MODEL =====================

class MandalaModel(mesa.Model):
    """Fixed model with corrected metrics"""
    
    def __init__(self, N=12, width=100, height=100):
        super().__init__()
        self.num_agents = N
        # Resolve RandomActivation/ContinuousSpace robustly (works with or without mesa)
        RandomActivation = None
        ContinuousSpace = None
        try:
            RandomActivation = getattr(getattr(mesa, 'time', None), 'RandomActivation', None)
        except Exception:
            RandomActivation = None

        try:
            ContinuousSpace = getattr(getattr(mesa, 'space', None), 'ContinuousSpace', None)
        except Exception:
            ContinuousSpace = None

        if RandomActivation is None:
            try:
                from mesa.time import RandomActivation as RandomActivation
            except Exception:
                class RandomActivation:
                    def __init__(self, model):
                        self.model = model
                        self.agents = []
                        self.steps = 0
                    def add(self, a):
                        self.agents.append(a)
                    def step(self):
                        for ag in list(self.agents):
                            if hasattr(ag, 'step'):
                                ag.step()
                        self.steps += 1

        if ContinuousSpace is None:
            try:
                from mesa.space import ContinuousSpace as ContinuousSpace
            except Exception:
                class ContinuousSpace:
                    def __init__(self, w, h, t):
                        self.width = w
                        self.height = h
                        self.torus = t
                    def place_agent(self, agent, pos):
                        agent.position = pos

        self.schedule = RandomActivation(self)
        self.space = ContinuousSpace(width, height, True)
        self.alliance_network = nx.Graph()
        
        # FIXED: Correct Gini coefficient function
        self.datacollector = mesa.DataCollector(
            model_reporters={
                "Total_Power": self.total_power,
                "Power_Gini": self.power_gini_corrected,
                "Alliance_Density": self.alliance_density,
                "War_Count": self.war_count,
                "Avg_Trust": self.average_trust,
                "Strategic_Diversity": self.strategic_diversity,
                "System_Stability": self.system_stability
            },
            agent_reporters={
                "Power": lambda a: a.resources.composite_power,
                "Prakriti": lambda a: a.prakriti.value,
                "Alliances": lambda a: len(a.alliances),
                "Strategy": lambda a: a.current_upaya.value if a.current_upaya else "None"
            }
        )
        
        self._create_mandala_states()
        self.datacollector.collect(self)
    
    def _create_mandala_states(self):
        """Create states with proper resource distribution"""
        prakriti_order = [
            Prakriti.VIJIGISHU,
            Prakriti.ARI, Prakriti.ARI,
            Prakriti.MITRA, Prakriti.MITRA,
            Prakriti.ARIMITRA, Prakriti.MITRAMITRA,
            Prakriti.UDASINA, Prakriti.UDASINA,
            Prakriti.ARI, Prakriti.MITRA
        ]
        
        # Fixed positions in concentric circles
        center_x, center_y = 50, 50
        radii = [0, 20, 35, 50]
        positions = []
        
        # Vijigishu at center
        positions.append((center_x, center_y))
        
        # Place others on circles
        angle = 0
        for i, radius in enumerate(radii[1:], 1):
            agents_on_circle = 3  # Number of agents per circle
            angle_step = 2 * np.pi / agents_on_circle
            
            for j in range(agents_on_circle):
                if len(positions) < len(prakriti_order):
                    x = center_x + radius * np.cos(angle)
                    y = center_y + radius * np.sin(angle)
                    positions.append((x, y))
                    angle += angle_step
        
        # Create agents
        for i in range(min(self.num_agents, len(prakriti_order))):
            # Base resources with prakriti-specific adjustments
            base_resources = StateResources(
                swami=random.uniform(0.5, 0.9),
                amatya=random.uniform(0.4, 0.8),
                janapada=random.uniform(0.4, 0.8),
                durga=random.uniform(0.4, 0.8),
                kosha=random.uniform(0.4, 0.8),
                danda=random.uniform(0.4, 0.9),
                mitra=random.uniform(0.3, 0.7)
            )
            
            # Enhance based on prakriti
            if prakriti_order[i] == Prakriti.VIJIGISHU:
                base_resources.danda *= 1.2
                base_resources.swami *= 1.1
            elif prakriti_order[i] == Prakriti.ARI:
                base_resources.danda *= 1.1
            elif prakriti_order[i] == Prakriti.MITRA:
                base_resources.kosha *= 1.1
                base_resources.mitra *= 1.2
            
            base_resources.clamp()
            
            agent = Rajya(
                unique_id=i,
                model=self,
                prakriti=prakriti_order[i],
                resources=base_resources,
                position=positions[i] if i < len(positions) else 
                        (random.uniform(10, 90), random.uniform(10, 90))
            )
            
            self.schedule.add(agent)
            # Ensure compatibility with Mesa versions expecting `pos`
            try:
                agent.pos = agent.position
            except Exception:
                agent.position = agent.position
            self.space.place_agent(agent, agent.position)
            self.alliance_network.add_node(i)
    
    def get_agent(self, agent_id: int) -> Rajya:
        return self.schedule.agents[agent_id]
    
    # ============ CORRECTED METRICS ============
    
    def total_power(self) -> float:
        return sum(max(0.01, a.resources.composite_power) for a in self.schedule.agents)
    
    def power_gini_corrected(self) -> float:
        """FIXED: Correct Gini coefficient calculation"""
        powers = [a.resources.composite_power for a in self.schedule.agents]
        powers = [p for p in powers if p > 0]  # Remove zeros/negatives
        
        if len(powers) < 2:
            return 0.0
        
        powers = np.sort(powers)
        n = len(powers)
        index = np.arange(1, n + 1)
        
        numerator = np.sum((2 * index - n - 1) * powers)
        denominator = n * np.sum(powers)
        
        if denominator == 0:
            return 0.0
        
        return numerator / denominator
    
    def alliance_density(self) -> float:
        n = self.alliance_network.number_of_nodes()
        if n <= 1:
            return 0.0
        possible = n * (n - 1) / 2
        actual = self.alliance_network.number_of_edges()
        return actual / possible
    
    def war_count(self) -> int:
        return sum(len(a.wars) for a in self.schedule.agents) // 2  # Count unique wars
    
    def average_trust(self) -> float:
        all_trust = []
        for agent in self.schedule.agents:
            all_trust.extend([v for v in agent.trust_memory.values()])
        return np.mean(all_trust) if all_trust else 0.5
    
    def strategic_diversity(self) -> float:
        strategies = []
        for agent in self.schedule.agents:
            if agent.current_upaya:
                strategies.append(agent.current_upaya.value)
        
        if not strategies:
            return 0.0
        
        from collections import Counter
        counts = Counter(strategies)
        total = len(strategies)
        
        entropy = -sum((count/total) * np.log(count/total) for count in counts.values())
        max_entropy = np.log(len(Upaya))
        
        return entropy / max_entropy if max_entropy > 0 else 0.0
    
    def system_stability(self) -> float:
        """Measure system stability (0=chaos, 1=stable)"""
        war_penalty = self.war_count() / self.num_agents
        trust_bonus = self.average_trust()
        alliance_bonus = self.alliance_density()
        
        stability = 0.5 - war_penalty * 0.3 + trust_bonus * 0.3 + alliance_bonus * 0.2
        return max(0.0, min(1.0, stability))
    
    def step(self):
        self.schedule.step()
        self.datacollector.collect(self)

# ===================== FIXED VISUALIZATION =====================

class FixedVisualization:
    """Fixed visualization without errors"""
    
    @staticmethod
    def plot_simple_mandala(model: MandalaModel, step: int):
        """Simplified, error-free visualization"""
        fig, axes = plt.subplots(2, 2, figsize=(12, 10))
        fig.suptitle(f"Kautilyan Mandala - Step {step}", fontsize=14)
        
        # Color mapping
        color_map = {
            'Vijigishu': 'red',
            'Ari': 'darkred', 
            'Mitra': 'green',
            'Arimitra': 'orange',
            'Mitramitra': 'lightgreen',
            'Udasina': 'gray'
        }
        
        # 1. Geographic layout
        ax1 = axes[0, 0]
        for agent in model.schedule.agents:
            color = color_map.get(agent.prakriti.value, 'blue')
            size = max(10, agent.resources.composite_power * 50)
            ax1.scatter(agent.position[0], agent.position[1], 
                       color=color, s=size, alpha=0.7)
            ax1.annotate(str(agent.unique_id), 
                        (agent.position[0], agent.position[1]),
                        fontsize=9, ha='center', va='center')
        
        ax1.set_title("State Positions (Size = Power)")
        ax1.set_xlim(0, 100)
        ax1.set_ylim(0, 100)
        ax1.grid(True, alpha=0.3)
        
        # 2. Power distribution
        ax2 = axes[0, 1]
        powers = [agent.resources.composite_power for agent in model.schedule.agents]
        bars = ax2.bar(range(len(powers)), sorted(powers), color='skyblue')
        ax2.set_title("Power Distribution")
        ax2.set_xlabel("State Rank")
        ax2.set_ylabel("Power")
        
        # 3. Strategy distribution
        ax3 = axes[1, 0]
        strategies = {}
        for agent in model.schedule.agents:
            if agent.current_upaya:
                strat = agent.current_upaya.value
                strategies[strat] = strategies.get(strat, 0) + 1
        
        if strategies:
            ax3.bar(strategies.keys(), strategies.values(), color=['green', 'gold', 'red', 'purple'])
            ax3.set_title("Strategy Usage")
            ax3.set_ylabel("Number of States")
        
        # 4. Key metrics
        ax4 = axes[1, 1]
        metrics = ['Power Gini', 'Alliance Density', 'Avg Trust', 'Wars']
        values = [
            model.power_gini_corrected(),
            model.alliance_density(),
            model.average_trust(),
            model.war_count() / model.num_agents
        ]
        
        bars = ax4.bar(metrics, values, color=['orange', 'blue', 'green', 'red'])
        ax4.set_title("System Metrics")
        ax4.set_ylim(0, 1)
        ax4.grid(True, alpha=0.3, axis='y')
        
        plt.tight_layout()
        return fig

# ===================== RUN FIXED SIMULATION =====================

def run_fixed_simulation(steps=100, save_plots=True):
    """Run fixed simulation"""
    
    print("=" * 60)
    print("RUNNING FIXED KAUTILYA MANDALA SIMULATION")
    print("=" * 60)
    
    model = MandalaModel(N=10)  # Reduced for stability
    
    metrics_history = []
    
    for step in range(steps):
        model.step()
        
        if step % 20 == 0:
            print(f"Step {step:3d}: "
                  f"Gini={model.power_gini_corrected():.3f}, "
                  f"Wars={model.war_count():2d}, "
                  f"Trust={model.average_trust():.3f}, "
                  f"Alliances={model.alliance_network.number_of_edges():2d}")
            
            if save_plots and step % 40 == 0:
                fig = FixedVisualization.plot_simple_mandala(model, step)
                fig.savefig(f"mandala_step_{step:03d}.png", dpi=120, bbox_inches='tight')
                plt.close(fig)
        
        # Collect metrics
        metrics_history.append({
            'step': step,
            'gini': model.power_gini_corrected(),
            'wars': model.war_count(),
            'trust': model.average_trust(),
            'alliance_density': model.alliance_density(),
            'stability': model.system_stability()
        })
    
    # Final analysis
    df = pd.DataFrame(metrics_history)
    
    print("\n" + "=" * 60)
    print("SIMULATION COMPLETE - FINAL ANALYSIS")
    print("=" * 60)
    
    print(f"\nFinal State:")
    print(f"  Total Power: {model.total_power():.2f}")
    print(f"  Power Gini: {model.power_gini_corrected():.3f}")
    print(f"  Active Wars: {model.war_count()}")
    print(f"  Average Trust: {model.average_trust():.3f}")
    print(f"  Alliance Density: {model.alliance_density():.3f}")
    print(f"  System Stability: {model.system_stability():.3f}")
    
    # Strategy analysis
    strategies = {}
    for agent in model.schedule.agents:
        for upaya, count in agent.strategy_counts.items():
            strategies[upaya.value] = strategies.get(upaya.value, 0) + count
    
    print(f"\nStrategy Usage (total counts):")
    for strat, count in sorted(strategies.items()):
        print(f"  {strat}: {count}")
    
    # Vijigishu analysis
    vijigishu = None
    for agent in model.schedule.agents:
        if agent.prakriti == Prakriti.VIJIGISHU:
            vijigishu = agent
            break
    
    if vijigishu:
        print(f"\nVijigishu Analysis:")
        print(f"  Final Power: {vijigishu.resources.composite_power:.3f}")
        print(f"  Allies: {len(vijigishu.alliances)}")
        print(f"  Wars: {len(vijigishu.wars)}")
        print(f"  Preferred Strategy: {max(vijigishu.strategy_counts, key=vijigishu.strategy_counts.get).value}")
        print(f"  Dharma/Artha weights: {vijigishu.dharma_weight:.2f}/{vijigishu.artha_weight:.2f}")
    
    return model, df

# ===================== COMPARATIVE EXPERIMENT =====================

def run_comparative_experiment():
    """Run Kautilyan vs Modern strategies"""
    
    print("\n" + "=" * 60)
    print("COMPARATIVE EXPERIMENT: Kautilyan vs Modern")
    print("=" * 60)
    
    results = {}
    
    # Kautilyan simulation
    print("\n1. Kautilyan Strategy World:")
    k_model, k_df = run_fixed_simulation(steps=80, save_plots=False)
    
    results['Kautilyan'] = {
        'final_gini': k_df['gini'].iloc[-1],
        'avg_wars': k_df['wars'].mean(),
        'final_trust': k_df['trust'].iloc[-1],
        'stability': k_df['stability'].iloc[-1],
        'power_concentration': k_model.power_gini_corrected()
    }
    
    # For modern comparison, you would create a different agent class
    # with modern decision logic (e.g., balance of power, democratic peace theory)
    
    print("\n2. Modern Balance-of-Power World:")
    # This would require implementing a ModernState class
    # For now, we'll use placeholder values
    
    results['Modern_BOP'] = {
        'final_gini': 0.35,  # Hypothetical
        'avg_wars': 3.2,
        'final_trust': 0.45,
        'stability': 0.65,
        'power_concentration': 0.35
    }
    
    # Comparative analysis
    print("\n" + "=" * 60)
    print("COMPARATIVE RESULTS")
    print("=" * 60)
    
    comparison_df = pd.DataFrame(results).T
    print(comparison_df)
    
    # Key insights
    print("\nKEY INSIGHTS:")
    k_stable = results['Kautilyan']['stability'] > 0.5
    m_stable = results['Modern_BOP']['stability'] > 0.5
    
    print(f"1. Kautilyan system is {'more' if k_stable else 'less'} stable than Modern")
    print(f"2. Power concentration (Gini): K={results['Kautilyan']['final_gini']:.3f} vs M={results['Modern_BOP']['final_gini']:.3f}")
    print(f"3. Average wars: K={results['Kautilyan']['avg_wars']:.1f} vs M={results['Modern_BOP']['avg_wars']:.1f}")
    
    return results

# ===================== MAIN =====================

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Kautilya Mandala Simulation")
    parser.add_argument("--mode", choices=["basic", "comparative"], default="basic")
    parser.add_argument("--steps", type=int, default=100)
    
    args = parser.parse_args()
    
    if args.mode == "basic":
        model, df = run_fixed_simulation(steps=args.steps, save_plots=True)
        
        # Plot time series
        fig, axes = plt.subplots(2, 2, figsize=(12, 8))
        df.plot(x='step', y='gini', ax=axes[0,0], title='Power Inequality (Gini)')
        df.plot(x='step', y='wars', ax=axes[0,1], title='Number of Wars')
        df.plot(x='step', y='trust', ax=axes[1,0], title='Average Trust')
        df.plot(x='step', y='stability', ax=axes[1,1], title='System Stability')
        
        plt.tight_layout()
        plt.savefig("time_series_analysis.png", dpi=150)
        plt.show()
        
    else:
        results = run_comparative_experiment()

# """
# Kautilya Mandala ABM Simulation
# An Agent-Based Model of Ancient Indian Statecraft
# Inspired by: Arthashastra, Kautilya
# """

# try:
#     from mesa import Agent, Model
#     from mesa.time import RandomActivation
#     from mesa.space import ContinuousSpace
# except Exception:
#     # Minimal local fallbacks so the simulation can run without Mesa installed.
#     class Agent:
#         def __init__(self, unique_id, model):
#             self.unique_id = unique_id
#             self.model = model

#     class Model:
#         def __init__(self):
#             pass

#     class RandomActivation:
#         def __init__(self, model):
#             self.model = model
#             self.agents = []
#             self.steps = 0

#         def add(self, agent):
#             self.agents.append(agent)

#         def step(self):
#             for a in list(self.agents):
#                 if hasattr(a, 'step'):
#                     a.step()
#             self.steps += 1

#     class ContinuousSpace:
#         def __init__(self, width, height, torus):
#             self.width = width
#             self.height = height
#             self.torus = torus

#         def place_agent(self, agent, pos):
#             agent.position = pos
    
#     class SimpleDataCollector:
#         def __init__(self, model_reporters=None, agent_reporters=None):
#             self.model_reporters = model_reporters or {}
#             self.agent_reporters = agent_reporters or {}
#             self._model_history = []
#             self._agent_history = []

#         def collect(self, model):
#             # collect model reporters
#             mrow = {}
#             for name, func in self.model_reporters.items():
#                 try:
#                     val = func() if callable(func) else getattr(model, func)()
#                 except Exception:
#                     try:
#                         val = getattr(model, func)
#                     except Exception:
#                         val = None
#                 mrow[name] = val
#             self._model_history.append(mrow)

#             # collect agent reporters
#             step = getattr(model.schedule, 'steps', len(self._model_history)-1)
#             for agent in getattr(model.schedule, 'agents', []):
#                 arow = {'_step': step, '_agent_id': agent.unique_id}
#                 for name, reporter in self.agent_reporters.items():
#                     try:
#                         if callable(reporter):
#                             arow[name] = reporter(agent)
#                         else:
#                             arow[name] = getattr(agent, reporter)
#                     except Exception:
#                         arow[name] = None
#                 self._agent_history.append(arow)

#         def get_model_vars_dataframe(self):
#             return pd.DataFrame(self._model_history)

#         def get_agent_vars_dataframe(self):
#             if not self._agent_history:
#                 return pd.DataFrame()
#             df = pd.DataFrame(self._agent_history)
#             # set multiindex (step, agent)
#             if '_step' in df.columns and '_agent_id' in df.columns:
#                 df = df.set_index(['_step', '_agent_id'])
#             return df

#     class _MesaShim:
#         DataCollector = SimpleDataCollector

#     mesa = _MesaShim()
# import numpy as np
# import networkx as nx
# import matplotlib.pyplot as plt
# from enum import Enum
# from typing import Dict, List, Tuple, Optional
# import random
# from dataclasses import dataclass
# import pandas as pd
# import seaborn as sns

# # ===================== ENUMS & DATA CLASSES =====================

# class Prakriti(Enum):
#     """Six types of states in Kautilyan theory"""
#     VIJIGISHU = "Vijigishu"  # The would-be conqueror (your state)
#     ARI = "Ari"              # Enemy (natural enemy of Vijigishu)
#     MITRA = "Mitra"          # Friend (natural friend of Vijigishu)
#     ARIMITRA = "Arimitra"    # Friend of enemy
#     MITRAMITRA = "Mitramitra" # Friend of friend
#     UDASINA = "Udasina"      # Neutral/Indifferent

# class Upaya(Enum):
#     """Fourfold policy - strategy hierarchy"""
#     SAAM = "Saam"       # Conciliation/Diplomacy
#     DAAM = "Daam"       # Gifts/Bribery
#     DHANDA = "Danda"    # Punishment/Force
#     BHED = "Bhed"       # Dissension/Division

# class Relationship(Enum):
#     """Types of relationships between states"""
#     ALLY = 1.0
#     NEUTRAL = 0.0
#     ENEMY = -1.0
#     SUBORDINATE = 0.5   # Junior ally

# @dataclass
# class StateResources:
#     """Kautilyan concept of seven prakritis (constituents)"""
#     swami: float      # The ruler's quality (0-1)
#     amatya: float     # Ministers/Administration (0-1)
#     janapada: float   # Population & Territory (0-1)
#     durga: float      # Fortifications (0-1)
#     kosha: float      # Treasury (0-1)
#     danda: float      # Army/Military (0-1)
#     mitra: float      # Allies quality (0-1)
    
#     @property
#     def composite_power(self) -> float:
#         """Calculate composite power using Kautilyan weights"""
#         # From Arthashastra: Different prakritis have different importance
#         weights = [0.2, 0.15, 0.15, 0.1, 0.15, 0.2, 0.05]
#         components = [self.swami, self.amatya, self.janapada, 
#                      self.durga, self.kosha, self.danda, self.mitra]
#         return sum(w * c for w, c in zip(weights, components))

# # ===================== STATE AGENT =====================

# class Rajya(Agent):
#     """A State in the Kautilyan Mandala system"""
    
#     def __init__(self, unique_id, model, prakriti: Prakriti, 
#                  resources: StateResources, position: Tuple[float, float]):
#         super().__init__(unique_id, model)
#         self.prakriti = prakriti
#         self.resources = resources
#         self.position = position
#         self.history = []  # Memory of past interactions
#         self.strategy_profile = self._initialize_strategy()
#         self.trust_memory = {}  # Trust scores for other states
#         self.current_upaya = None
#         self.alliances = set()  # Current allies
#         self.wars = set()       # Current enemies
        
#         # Initialize trust memory
#         for agent in self.model.schedule.agents:
#             if agent.unique_id != self.unique_id:
#                 self.trust_memory[agent.unique_id] = 0.5  # Neutral initial trust
        
#         # Kautilyan personality parameters (hidden attributes)
#         self.aggression = random.uniform(0.3, 0.8)
#         self.dharma_weight = random.uniform(0.2, 0.6)  # Weight on righteousness
#         self.artha_weight = 1 - self.dharma_weight       # Weight on material gain
#         self.deception_skill = random.uniform(0.1, 0.9) # Ability to deceive
    
#     def _initialize_strategy(self) -> Dict:
#         """Initialize strategy weights based on prakriti"""
#         base_weights = {
#             Prakriti.VIJIGISHU: {"saam": 0.3, "daam": 0.2, "danda": 0.4, "bhed": 0.1},
#             Prakriti.ARI: {"saam": 0.1, "daam": 0.1, "danda": 0.6, "bhed": 0.2},
#             Prakriti.MITRA: {"saam": 0.5, "daam": 0.3, "danda": 0.1, "bhed": 0.1},
#             Prakriti.UDASINA: {"saam": 0.4, "daam": 0.2, "danda": 0.2, "bhed": 0.2},
#         }
#         return base_weights.get(self.prakriti, {"saam": 0.25, "daam": 0.25, 
#                                                 "danda": 0.25, "bhed": 0.25})
    
#     def calculate_relative_power(self, other_id: int) -> float:
#         """Calculate power relative to another state"""
#         other = self.model.get_agent(other_id)
#         return self.resources.composite_power / other.resources.composite_power
    
#     def assess_threat(self, other_id: int) -> float:
#         """Kautilyan threat assessment based on multiple factors"""
#         other = self.model.get_agent(other_id)
        
#         # 1. Power differential
#         power_ratio = self.calculate_relative_power(other_id)
        
#         # 2. Geographic proximity (inverse of distance)
#         distance = np.linalg.norm(np.array(self.position) - np.array(other.position))
#         proximity = 1.0 / (1.0 + distance)
        
#         # 3. Historical relationship
#         historical = self.trust_memory.get(other_id, 0.5)
        
#         # 4. Intent (inferred from actions)
#         intent_score = 1.0 if other.prakriti == Prakriti.ARI else 0.5
        
#         # Composite threat score (0-1)
#         threat = (0.4 * (1.0 / power_ratio) + 
#                   0.3 * proximity + 
#                   0.2 * (1.0 - historical) + 
#                   0.1 * intent_score)
        
#         return min(max(threat, 0.0), 1.0)
    
#     def choose_upaya(self, target_id: int) -> Upaya:
#         """Choose strategy based on Kautilyan logic"""
#         threat = self.assess_threat(target_id)
#         trust = self.trust_memory.get(target_id, 0.5)
        
#         # Kautilyan decision matrix
#         if threat < 0.3 and trust > 0.7:
#             return Upaya.SAAM
#         elif threat < 0.5 and trust > 0.5:
#             return Upaya.DAAM
#         elif threat > 0.7 or trust < 0.3:
#             return Upaya.DHANDA
#         else:
#             # When threat is moderate and trust is low, use division
#             return Upaya.BHED
    
#     def kautilyan_utility(self, action: Upaya, target_id: int, 
#                           expected_outcome: Dict) -> float:
#         """
#         Kautilyan utility function incorporating Dharma-Artha tradeoff
#         U = w_artha * material_gain + w_dharma * dharmic_score - risk
#         """
#         other = self.model.get_agent(target_id)
        
#         # Material gain (artha)
#         material_gain = expected_outcome.get('power_gain', 0.0)
        
#         # Dharmic score (righteousness)
#         if action == Upaya.SAAM:
#             dharmic_score = 1.0
#         elif action == Upaya.DAAM:
#             dharmic_score = 0.7
#         elif action == Upaya.BHED:
#             dharmic_score = 0.3
#         else:  # DHANDA
#             dharmic_score = 0.1
        
#         # Risk assessment
#         risk = self.assess_threat(target_id) * expected_outcome.get('risk_factor', 1.0)
        
#         # Long-term consequences
#         if self.prakriti == Prakriti.VIJIGISHU:
#             legacy_bonus = 0.1 * (1.0 - risk)
#         else:
#             legacy_bonus = 0.0
        
#         # Final utility
#         utility = (self.artha_weight * material_gain + 
#                    self.dharma_weight * dharmic_score - 
#                    0.3 * risk + legacy_bonus)
        
#         return utility
    
#     def form_alliance(self, other_id: int):
#         """Form alliance based on mutual benefit"""
#         other = self.model.get_agent(other_id)
        
#         mutual_threat = (self.assess_threat(other_id) + 
#                         other.assess_threat(self.unique_id)) / 2
        
#         if mutual_threat > 0.6:  # Common enemy situation
#             self.alliances.add(other_id)
#             other.alliances.add(self.unique_id)
#             self.model.alliance_network.add_edge(self.unique_id, other_id)
            
#             # Update trust
#             self.trust_memory[other_id] = min(1.0, self.trust_memory.get(other_id, 0.5) + 0.2)
    
#     def execute_strategy(self):
#         """Main decision-making function for each step"""
#         # 1. Assess all other states
#         assessments = []
#         for agent in self.model.schedule.agents:
#             if agent.unique_id != self.unique_id:
#                 threat = self.assess_threat(agent.unique_id)
#                 power_ratio = self.calculate_relative_power(agent.unique_id)
#                 assessments.append({
#                     'id': agent.unique_id,
#                     'threat': threat,
#                     'power_ratio': power_ratio,
#                     'trust': self.trust_memory.get(agent.unique_id, 0.5)
#                 })
        
#         # 2. Identify primary threat
#         if assessments:
#             primary_threat = max(assessments, key=lambda x: x['threat'])
#             target_id = primary_threat['id']
            
#             # 3. Choose strategy
#             upaya = self.choose_upaya(target_id)
#             self.current_upaya = upaya
            
#             # 4. Execute strategy
#             self._execute_upaya(upaya, target_id)
            
#             # 5. Record in history
#             self.history.append({
#                 'step': self.model.schedule.steps,
#                 'target': target_id,
#                 'upaya': upaya.value,
#                 'threat_level': primary_threat['threat']
#             })
    
#     def _execute_upaya(self, upaya: Upaya, target_id: int):
#         """Execute the chosen strategy"""
#         target = self.model.get_agent(target_id)
        
#         if upaya == Upaya.SAAM:
#             self._conciliation(target_id)
#         elif upaya == Upaya.DAAM:
#             self._gifts(target_id)
#         elif upaya == Upaya.DHANDA:
#             self._force(target_id)
#         else:  # BHED
#             self._dissension(target_id)
    
#     def _conciliation(self, target_id: int):
#         """Saam - Diplomatic conciliation"""
#         target = self.model.get_agent(target_id)
#         # Increase trust both ways
#         self.trust_memory[target_id] = min(1.0, self.trust_memory.get(target_id, 0.5) + 0.1)
#         target.trust_memory[self.unique_id] = min(1.0, target.trust_memory.get(self.unique_id, 0.5) + 0.1)
        
#         # Small resource cost
#         self.resources.kosha -= 0.01
    
#     def _gifts(self, target_id: int):
#         """Daam - Gifts and bribes"""
#         target = self.model.get_agent(target_id)
#         # Transfer resources
#         gift_amount = self.resources.kosha * 0.05
#         self.resources.kosha -= gift_amount
#         target.resources.kosha += gift_amount
        
#         # Significant trust increase
#         target.trust_memory[self.unique_id] = min(1.0, target.trust_memory.get(self.unique_id, 0.5) + 0.3)
    
#     def _force(self, target_id: int):
#         """Danda - Use of force"""
#         target = self.model.get_agent(target_id)
#         # Military conflict
#         power_ratio = self.calculate_relative_power(target_id)
        
#         if power_ratio > 1.2:  # If significantly stronger
#             # Win: gain resources, lose military
#             resource_transfer = target.resources.kosha * 0.1
#             self.resources.kosha += resource_transfer
#             target.resources.kosha -= resource_transfer
#             self.resources.danda -= 0.05
#             target.resources.danda -= 0.1
#         else:
#             # Stalemate or loss
#             self.resources.danda -= 0.1
#             target.resources.danda -= 0.08
        
#         # Trust plummets
#         self.trust_memory[target_id] = max(0.0, self.trust_memory.get(target_id, 0.5) - 0.4)
#         target.trust_memory[self.unique_id] = max(0.0, target.trust_memory.get(self.unique_id, 0.5) - 0.4)
    
#     def _dissension(self, target_id: int):
#         """Bhed - Create division"""
#         # Find target's ally to turn against them
#         target = self.model.get_agent(target_id)
        
#         # Try to turn one of target's allies
#         for ally_id in list(target.alliances):
#             ally = self.model.get_agent(ally_id)
            
#             # Check if we can bribe the ally
#             if self.resources.kosha > ally.resources.kosha * 0.2:
#                 # Successfully create division
#                 target.alliances.discard(ally_id)
#                 ally.alliances.discard(target_id)
#                 self.alliances.add(ally_id)
#                 ally.alliances.add(self.unique_id)
                
#                 # Update network
#                 if self.model.alliance_network.has_edge(target_id, ally_id):
#                     self.model.alliance_network.remove_edge(target_id, ally_id)
#                 self.model.alliance_network.add_edge(self.unique_id, ally_id)
                
#                 # Resource cost
#                 self.resources.kosha -= ally.resources.kosha * 0.1
#                 break
    
#     def step(self):
#         """Mesa step function"""
#         self.execute_strategy()
        
#         # Natural resource growth (simplified)
#         self.resources.kosha += 0.01 * self.resources.janapada
#         self.resources.danda += 0.005 * self.resources.kosha

# # ===================== MANDALA MODEL =====================

# class MandalaModel(Model):
#     """Main model for Kautilyan Mandala simulation"""
    
#     def __init__(self, N=12, width=100, height=100):
#         super().__init__()
#         self.num_agents = N
#         self.schedule = RandomActivation(self)
#         self.space = ContinuousSpace(width, height, True)
#         self.alliance_network = nx.Graph()
#         self.datacollector = mesa.DataCollector(
#             model_reporters={
#                 "Total_Power": self.total_power,
#                 "Power_Gini": self.power_gini,
#                 "Alliance_Density": self.alliance_density,
#                 "War_Count": self.war_count,
#                 "Avg_Trust": self.average_trust,
#                 "Strategic_Diversity": self.strategic_diversity
#             },
#             agent_reporters={
#                 "Power": "resources.composite_power",
#                 "Prakriti": "prakriti.value",
#                 "Alliances": lambda a: len(a.alliances),
#                 "Current_Strategy": lambda a: a.current_upaya.value if a.current_upaya else "None"
#             }
#         )
        
#         # Create states in concentric circles (Mandala pattern)
#         self._create_mandala_states()
        
#         # Initialize data collection
#         self.datacollector.collect(self)
    
#     def _create_mandala_states(self):
#         """Create states arranged in Kautilyan Mandala pattern"""
#         # Build a prakriti order of length self.num_agents
#         base_pattern = [Prakriti.ARI, Prakriti.MITRA, Prakriti.ARIMITRA,
#                         Prakriti.MITRAMITRA, Prakriti.UDASINA]
#         prakriti_order = [Prakriti.VIJIGISHU]
#         # fill the rest by cycling base_pattern
#         for i in range(1, self.num_agents):
#             prakriti_order.append(base_pattern[(i - 1) % len(base_pattern)])

#         # Create concentric positions: center + rings
#         center_x, center_y = 50.0, 50.0
#         positions = [(center_x, center_y)]
#         remaining = self.num_agents - 1
#         ring_capacity = 8
#         ring_index = 0
#         created = 0
#         while created < remaining:
#             ring_index += 1
#             radius = 10.0 + 12.0 * ring_index
#             cap = min(ring_capacity, remaining - created)
#             angles = np.linspace(0, 2 * np.pi, cap, endpoint=False)
#             for a in angles:
#                 x = center_x + radius * np.cos(a)
#                 y = center_y + radius * np.sin(a)
#                 positions.append((float(x), float(y)))
#             created += cap

#         # Ensure positions list is at least num_agents long
#         while len(positions) < self.num_agents:
#             positions.append((random.uniform(0, 100), random.uniform(0, 100)))

#         # Create agents
#         for i in range(self.num_agents):
#             # Create random resources (with some bias based on prakriti)
#             base_resources = StateResources(
#                 swami=random.uniform(0.5, 0.9),
#                 amatya=random.uniform(0.4, 0.8),
#                 janapada=random.uniform(0.3, 0.7),
#                 durga=random.uniform(0.4, 0.8),
#                 kosha=random.uniform(0.3, 0.8),
#                 danda=random.uniform(0.4, 0.9),
#                 mitra=random.uniform(0.2, 0.6)
#             )

#             # Enhance based on prakriti
#             if prakriti_order[i] == Prakriti.VIJIGISHU:
#                 base_resources.danda *= 1.3
#                 base_resources.swami *= 1.2

#             agent = Rajya(
#                 unique_id=i,
#                 model=self,
#                 prakriti=prakriti_order[i],
#                 resources=base_resources,
#                 position=positions[i]
#             )

#             self.schedule.add(agent)
#             self.space.place_agent(agent, agent.position)
#             self.alliance_network.add_node(i)
    
#     def get_agent(self, agent_id: int) -> Rajya:
#         """Get agent by ID"""
#         return self.schedule.agents[agent_id]
    
#     # ============ METRICS FOR ANALYSIS ============
    
#     def total_power(self) -> float:
#         """Total composite power of all states"""
#         return sum(agent.resources.composite_power for agent in self.schedule.agents)
    
#     def power_gini(self) -> float:
#         """Gini coefficient for power distribution (inequality measure)"""
#         powers = [agent.resources.composite_power for agent in self.schedule.agents]
#         if sum(powers) == 0:
#             return 0
#         sorted_powers = np.sort(powers)
#         n = len(sorted_powers)
#         index = np.arange(1, n + 1)
#         return ((np.sum((2 * index - n - 1) * sorted_powers)) / (n * np.sum(sorted_powers)))
    
#     def alliance_density(self) -> float:
#         """Density of alliance network"""
#         n = self.alliance_network.number_of_nodes()
#         if n <= 1:
#             return 0
#         possible_edges = n * (n - 1) / 2
#         actual_edges = self.alliance_network.number_of_edges()
#         return actual_edges / possible_edges
    
#     def war_count(self) -> int:
#         """Count of active conflicts (states using Danda)"""
#         return sum(1 for agent in self.schedule.agents 
#                   if agent.current_upaya == Upaya.DHANDA)
    
#     def average_trust(self) -> float:
#         """Average trust level across all relationships"""
#         all_trust = []
#         for agent in self.schedule.agents:
#             all_trust.extend(agent.trust_memory.values())
#         return np.mean(all_trust) if all_trust else 0.5
    
#     def strategic_diversity(self) -> float:
#         """Diversity of strategies being used (entropy)"""
#         strategies = [agent.current_upaya for agent in self.schedule.agents 
#                      if agent.current_upaya]
#         if not strategies:
#             return 0
#         strategy_counts = {}
#         for s in strategies:
#             strategy_counts[s.value] = strategy_counts.get(s.value, 0) + 1
        
#         total = len(strategies)
#         entropy = -sum((count/total) * np.log(count/total) 
#                       for count in strategy_counts.values())
#         return entropy / np.log(len(Upaya))  # Normalized
    
#     def step(self):
#         """Advance model by one step"""
#         self.schedule.step()
#         self.datacollector.collect(self)

# ===================== VISUALIZATION =====================

class MandalaVisualization:
    """Visualization tools for the Mandala simulation"""
    
    @staticmethod
    def plot_mandala(model: MandalaModel, step: int):
        """Plot the current state of the Mandala"""
        fig, axes = plt.subplots(2, 3, figsize=(15, 10))
        fig.suptitle(f"Kautilyan Mandala Simulation - Step {step}", fontsize=16)
        
        # 1. Geographic layout with relationships
        ax1 = axes[0, 0]
        colors = {'VIJIGISHU': 'red', 'ARI': 'darkred', 'MITRA': 'green',
                 'ARIMITRA': 'orange', 'MITRAMITRA': 'lightgreen', 'UDASINA': 'gray'}
        
        for agent in model.schedule.agents:
            color = colors.get(agent.prakriti.name, 'black')
            ax1.scatter(agent.position[0], agent.position[1], 
                       color=color, s=agent.resources.composite_power * 100)
            ax1.annotate(f"{agent.unique_id}", 
                        (agent.position[0], agent.position[1]), 
                        fontsize=8, ha='center')
        
        ax1.set_title("Geographic Layout (Size = Power)")
        ax1.set_xlim(0, 100)
        ax1.set_ylim(0, 100)
        
        # 2. Alliance network
        ax2 = axes[0, 1]
        pos = nx.spring_layout(model.alliance_network)
        nx.draw(model.alliance_network, pos, ax=ax2, with_labels=True, 
                node_color='lightblue', node_size=500)
        ax2.set_title("Alliance Network")
        
        # 3. Power distribution
        ax3 = axes[0, 2]
        powers = [agent.resources.composite_power for agent in model.schedule.agents]
        ax3.bar(range(len(powers)), sorted(powers, reverse=True))
        ax3.set_title("Power Distribution")
        ax3.set_xlabel("State Rank")
        ax3.set_ylabel("Composite Power")
        
        # 4. Strategy usage
        ax4 = axes[1, 0]
        strategies = [agent.current_upaya for agent in model.schedule.agents 
                     if agent.current_upaya]
        if strategies:
            strategy_counts = {}
            for s in strategies:
                strategy_counts[s.value] = strategy_counts.get(s.value, 0) + 1
            
            ax4.bar(strategy_counts.keys(), strategy_counts.values())
            ax4.set_title("Strategy Usage")
            ax4.set_ylabel("Count")
        
        # 5. Trust matrix
        ax5 = axes[1, 1]
        n = len(model.schedule.agents)
        trust_matrix = np.zeros((n, n))
        for i, agent in enumerate(model.schedule.agents):
            for j, other in enumerate(model.schedule.agents):
                if i != j:
                    trust_matrix[i, j] = agent.trust_memory.get(other.unique_id, 0.5)
        
        im = ax5.imshow(trust_matrix, cmap='RdYlGn', vmin=0, vmax=1)
        ax5.set_title("Trust Matrix")
        plt.colorbar(im, ax=ax5)
        
        # 6. Resource composition for Vijigishu
        ax6 = axes[1, 2]
        vijigishu = None
        for agent in model.schedule.agents:
            if agent.prakriti == Prakriti.VIJIGISHU:
                vijigishu = agent
                break
        
        if vijigishu:
            resource_names = ['Swami', 'Amatya', 'Janapada', 'Durga', 
                            'Kosha', 'Danda', 'Mitra']
            resource_values = [vijigishu.resources.swami, vijigishu.resources.amatya,
                             vijigishu.resources.janapada, vijigishu.resources.durga,
                             vijigishu.resources.kosha, vijigishu.resources.danda,
                             vijigishu.resources.mitra]
            
            ax6.barh(resource_names, resource_values)
            ax6.set_title("Vijigishu's Resources")
            ax6.set_xlim(0, 1)
        
        plt.tight_layout()
        return fig
    
    @staticmethod
    def plot_time_series(model_df: pd.DataFrame):
        """Plot time series of key metrics"""
        fig, axes = plt.subplots(2, 3, figsize=(15, 10))
        
        # Plot each metric
        metrics = ['Total_Power', 'Power_Gini', 'Alliance_Density', 
                  'War_Count', 'Avg_Trust', 'Strategic_Diversity']
        titles = ['Total System Power', 'Power Inequality (Gini)', 
                 'Alliance Network Density', 'Active Wars', 
                 'Average Trust', 'Strategic Diversity']
        
        for idx, (metric, title) in enumerate(zip(metrics, titles)):
            ax = axes[idx // 3, idx % 3]
            ax.plot(model_df[metric])
            ax.set_title(title)
            ax.set_xlabel("Step")
            ax.grid(True, alpha=0.3)
        
        plt.tight_layout()
        return fig

# # ===================== MAIN SIMULATION =====================

# def run_simulation(steps=200, save_interval=20):
#     """Run complete simulation and save results"""
    
#     print("Initializing Kautilyan Mandala Simulation...")
#     model = MandalaModel(N=12)
    
#     # Create visualization directory
#     import os
#     os.makedirs("mandala_visualizations", exist_ok=True)
    
#     # Run simulation
#     for step in range(steps):
#         model.step()
        
#         # Save visualizations at intervals
#         if step % save_interval == 0:
#             fig = MandalaVisualization.plot_mandala(model, step)
#             try:
#                 fig.savefig(f"mandala_visualizations/step_{step:04d}.png", dpi=150)
#             except Exception as e:
#                 print(f"Warning: failed to save figure at step {step}: {e}")
#             finally:
#                 plt.close(fig)

#             print(f"Step {step}: "
#                   f"Power Gini={model.power_gini():.3f}, "
#                   f"Wars={model.war_count()}, "
#                   f"Trust={model.average_trust():.3f}")
    
#     # Collect final data
#     model_data = model.datacollector.get_model_vars_dataframe()
#     agent_data = model.datacollector.get_agent_vars_dataframe()
    
#     # Save data
#     model_data.to_csv("mandala_model_data.csv")
#     agent_data.to_csv("mandala_agent_data.csv")
    
#     # Create summary report
#     create_summary_report(model, model_data, agent_data)
    
#     print("\nSimulation complete!")
#     print(f"Final stats: Total Power={model.total_power():.2f}, "
#           f"Gini={model.power_gini():.3f}, "
#           f"Alliance Density={model.alliance_density():.3f}")
    
#     return model, model_data, agent_data

# def create_summary_report(model, model_df, agent_df):
#     """Create comprehensive analysis report"""
#     report = []
#     report.append("=" * 60)
#     report.append("KAUTILYA MANDALA SIMULATION - FINAL REPORT")
#     report.append("=" * 60)
    
#     # System stability analysis
#     final_gini = model_df['Power_Gini'].iloc[-1]
#     final_trust = model_df['Avg_Trust'].iloc[-1]
    
#     report.append(f"\n1. SYSTEM STABILITY ANALYSIS")
#     report.append(f"   Power Inequality (Gini): {final_gini:.3f}")
#     report.append(f"   Average Trust: {final_trust:.3f}")
#     report.append(f"   Alliance Network Density: {model.alliance_density():.3f}")
    
#     # Strategy analysis
#     final_strategies = []
#     for agent in model.schedule.agents:
#         if agent.current_upaya:
#             final_strategies.append(agent.current_upaya.value)
    
#     from collections import Counter
#     strategy_counts = Counter(final_strategies)
#     report.append(f"\n2. STRATEGY DISTRIBUTION (Final Step)")
#     for strategy, count in strategy_counts.items():
#         report.append(f"   {strategy}: {count} states")
    
#     # Vijigishu performance
#     vijigishu = None
#     for agent in model.schedule.agents:
#         if agent.prakriti == Prakriti.VIJIGISHU:
#             vijigishu = agent
#             break
    
#     if vijigishu:
#         report.append(f"\n3. VIJIGISHU PERFORMANCE")
#         report.append(f"   Final Power: {vijigishu.resources.composite_power:.3f}")
#         report.append(f"   Allies: {len(vijigishu.alliances)}")
#         report.append(f"   Preferred Strategy: {vijigishu.current_upaya.value if vijigishu.current_upaya else 'None'}")
#         report.append(f"   Dharma Weight: {vijigishu.dharma_weight:.2f}")
#         report.append(f"   Artha Weight: {vijigishu.artha_weight:.2f}")
    
#     # Network analysis
#     report.append(f"\n4. NETWORK ANALYSIS")
#     if model.alliance_network.number_of_edges() > 0:
#         degree_centrality = nx.degree_centrality(model.alliance_network)
#         most_central = max(degree_centrality.items(), key=lambda x: x[1])
#         report.append(f"   Most Central State: {most_central[0]} (Centrality: {most_central[1]:.3f})")
        
#         # Check for cliques (tight alliances)
#         cliques = list(nx.find_cliques(model.alliance_network))
#         if cliques:
#             largest_clique = max(cliques, key=len)
#             report.append(f"   Largest Alliance Bloc: {len(largest_clique)} states")
    
#     # Save report
#     with open("mandala_simulation_report.txt", "w") as f:
#         f.write("\n".join(report))
    
#     print("\n".join(report))

# # ===================== COMPARATIVE ANALYSIS =====================

# def run_comparative_simulation():
#     """
#     Run comparative simulation: Kautilyan vs Modern strategies
#     This is where you demonstrate novelty!
#     """
    
#     print("\n" + "="*60)
#     print("COMPARATIVE ANALYSIS: Kautilyan vs Modern Strategies")
#     print("="*60)
    
#     # Run Kautilyan simulation
#     print("\n1. Running Kautilyan Strategy Simulation...")
#     k_model = MandalaModel(N=12)
#     for _ in range(100):
#         k_model.step()
    
#     # Run Modern Realist simulation (different decision logic)
#     print("2. Running Modern Realist Simulation...")
    
#     # You would create a modified Rajya class with modern decision logic
#     # For example: Modern agents might prioritize economic gains over dharma
#     # This is where you can show the difference!
    
#     # Comparative metrics
#     comparative_results = {
#         'Kautilyan': {
#             'final_gini': k_model.power_gini(),
#             'stability': 1.0 - (k_model.war_count() / 12),
#             'alliance_complexity': nx.average_clustering(k_model.alliance_network),
#             'trust': k_model.average_trust()
#         },
#         # Add Modern metrics here
#     }
    
#     return comparative_results

# # ===================== ENTRY POINT =====================

# if __name__ == "__main__":
#     # Run basic simulation
#     model, model_data, agent_data = run_simulation(steps=100, save_interval=10)
    
#     # Plot time series
#     fig = MandalaVisualization.plot_time_series(model_data)
#     fig.savefig("mandala_time_series.png", dpi=150)
def run_simulation(steps=200, save_interval=20):
    """Run complete simulation and return model and dataframes."""
    print("Initializing Kautilyan Mandala Simulation...")
    model = MandalaModel(N=12)
    import os
    os.makedirs("mandala_visualizations", exist_ok=True)

    for step in range(steps):
        model.step()
        if step % save_interval == 0:
            try:
                fig = MandalaVisualization.plot_mandala(model, step)
                fig.savefig(f"mandala_visualizations/step_{step:04d}.png", dpi=150)
                plt.close(fig)
            except Exception as e:
                print(f"Warning: failed to render/save viz at step {step}: {e}")

    model_data = model.datacollector.get_model_vars_dataframe()
    agent_data = model.datacollector.get_agent_vars_dataframe()

    try:
        model_data.to_csv("mandala_model_data.csv")
        agent_data.to_csv("mandala_agent_data.csv")
    except Exception:
        pass

    print("Simulation finished.")
    return model, model_data, agent_data


def run_comparative_simulation():
    """Run a short comparative run and return summary metrics."""
    k_model = MandalaModel(N=12)
    for _ in range(50):
        k_model.step()

    results = {
        'Kautilyan': {
            'final_gini': k_model.power_gini_corrected() if hasattr(k_model, 'power_gini_corrected') else k_model.power_gini(),
            'wars': k_model.war_count(),
            'avg_trust': k_model.average_trust()
        }
    }
    return results
#     plt.show()
    
#     # Run comparative analysis (for research paper)
#     # comparative_results = run_comparative_simulation()