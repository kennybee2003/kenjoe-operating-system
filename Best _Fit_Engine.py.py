from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class CollectionNode:
    node_id: str
    uuid: str
    twi_x: float
    twi_y: float
    demand_vector: Tuple[float, float, float, float]  # (IO, DSP, Crypto, Render)
    cpu_load: float          # 0.0 to 1.0
    ram_load: float          # 0.0 to 1.0
    max_entourage: int = 4
    verified_hash: str = ""
    attached_entourage: List[str] = field(default_factory=list)
    mirror_rig_id: Optional[str] = None

    @property
    def twi_address(self) -> str:
        return f"TWI_2D_{int(self.twi_x)}_{int(self.twi_y)}_{self.node_id}"

    @property
    def headroom(self) -> float:
        return max(0.0, 1.0 - (0.6 * self.cpu_load + 0.4 * self.ram_load))


@dataclass
class BuxleyEntourage:
    unit_id: str
    uuid: str
    parent_uuid: str
    twi_x: float
    twi_y: float
    capability_vector: Tuple[float, float, float, float]  # (IO, DSP, Crypto, Render)
    base_latency_ms: float
    verified_hash: str = ""
    current_node_id: Optional[str] = None
    last_tether_ts: float = 0.0

    def orbital_address(self, parent_node: CollectionNode) -> str:
        return f"{parent_node.twi_address}::ENT_{self.unit_id}"


@dataclass
class AdvisoryDirective:
    action: str              # "TETHER" | "RE_TETHER" | "QUARANTINE" | "HOLD"
    entourage_id: str
    source_node_id: Optional[str]
    target_node_id: Optional[str]
    score: float
    latency_ms: float
    twi_orbital_route: str
    reason: str


class MultiverseValidator:
    """Enforces SHA-256 UUID integrity and parent-entourage chain-of-custody."""

    @staticmethod
    def compute_fingerprint(uuid: str, salt: str = "KENJOE_MV_V2") -> str:
        return hashlib.sha256(f"{salt}:{uuid}".encode("utf-8")).hexdigest()

    def verify_node(self, node: CollectionNode) -> bool:
        expected = self.compute_fingerprint(node.uuid)
        return bool(node.uuid.startswith("kj-node-v2-") and node.verified_hash == expected)

    def verify_entourage(self, unit: BuxleyEntourage, parent: CollectionNode) -> bool:
        expected = self.compute_fingerprint(f"{parent.uuid}:{unit.uuid}")
        return bool(
            unit.uuid.startswith("kj-ent-v2-")
            and unit.parent_uuid == parent.uuid
            and unit.verified_hash == expected
        )


class BestFitRoutingEngine:
    """
    KenJoe Multiverse OS 'Best Fit' Advisory & Auto-Re-Tethering Engine.
    """

    def __init__(
        self,
        w_affinity: float = 0.45,
        w_latency: float = 0.35,
        w_headroom: float = 0.20,
        max_latency_ms: float = 12.0,
        retether_delta_threshold: float = 0.14,
        cooldown_seconds: float = 3.0,
    ) -> None:
        self.w_affinity = w_affinity
        self.w_latency = w_latency
        self.w_headroom = w_headroom
        self.max_latency_ms = max_latency_ms
        self.retether_delta_threshold = retether_delta_threshold
        self.cooldown_seconds = cooldown_seconds
        self.validator = MultiverseValidator()

    @staticmethod
    def _cosine_affinity(
        demand: Tuple[float, float, float, float],
        capability: Tuple[float, float, float, float],
    ) -> float:
        dot = sum(d * c for d, c in zip(demand, capability))
        mag_d = math.sqrt(sum(d * d for d in demand))
        mag_c = math.sqrt(sum(c * c for c in capability))
        if mag_d == 0.0 or mag_c == 0.0:
            return 0.0
        return dot / (mag_d * mag_c)

    def _effective_latency_ms(self, node: CollectionNode, unit: BuxleyEntourage) -> float:
        spatial_dist = math.hypot(node.twi_x - unit.twi_x, node.twi_y - unit.twi_y)
        # 0.05 ms propagation penalty per TWI 2D grid unit
        return unit.base_latency_ms + (spatial_dist * 0.05)

    def score_pair(
        self, node: CollectionNode, unit: BuxleyEntourage, ignore_self_slot: bool = False
    ) -> Tuple[float, float]:
        latency = self._effective_latency_ms(node, unit)
        if latency > self.max_latency_ms:
            return -1.0, latency

        active_count = len(node.attached_entourage) - (
            1 if ignore_self_slot and unit.unit_id in node.attached_entourage else 0
        )
        if active_count >= node.max_entourage:
            return -1.0, latency

        affinity = self._cosine_affinity(node.demand_vector, unit.capability_vector)
        latency_score = max(0.0, 1.0 - (latency / self.max_latency_ms))
        headroom_score = node.headroom

        # Soft crowding penalty as node approaches max_entourage
        load_ratio = active_count / max(1, node.max_entourage)
        crowding_penalty = 0.15 * (load_ratio ** 2)

        composite = (
            (self.w_affinity * affinity)
            + (self.w_latency * latency_score)
            + (self.w_headroom * headroom_score)
            - crowding_penalty
        )
        return round(max(0.0, composite), 4), round(latency, 3)

    def evaluate_topology(
        self,
        nodes: Dict[str, CollectionNode],
        entourage_fleet: List[BuxleyEntourage],
    ) -> List[AdvisoryDirective]:
        now = time.time()
        directives: List[AdvisoryDirective] = []

        # 1. Filter and validate active Collection Nodes
        valid_nodes: Dict[str, CollectionNode] = {
            nid: node for nid, node in nodes.items() if self.validator.verify_node(node)
        }

        for unit in entourage_fleet:
            current_node = valid_nodes.get(unit.current_node_id or "")

            # 2. Evaluate all valid candidate nodes for this Entourage unit
            candidates: List[Tuple[float, float, CollectionNode]] = []
            for node in valid_nodes.values():
                if not self.validator.verify_entourage(unit, node):
                    continue
                is_current = node.node_id == unit.current_node_id
                score, latency = self.score_pair(node, unit, ignore_self_slot=is_current)
                if score >= 0.0:
                    candidates.append((score, latency, node))

            if not candidates:
                directives.append(
                    AdvisoryDirective(
                        action="QUARANTINE",
                        entourage_id=unit.unit_id,
                        source_node_id=unit.current_node_id,
                        target_node_id=None,
                        score=0.0,
                        latency_ms=-1.0,
                        twi_orbital_route="TWI_2D_QUARANTINE_BUFFER",
                        reason="Failed UUID chain-of-custody or exceeded max latency/capacity.",
                    )
                )
                continue

            # Sort descending by Best Fit score
            candidates.sort(key=lambda item: item[0], reverse=True)
            best_score, best_latency, best_node = candidates[0]

            # 3. Initial Tethering (Unassigned or orphaned unit)
            if current_node is None:
                self._bind_unit(unit, best_node, now)
                directives.append(
                    AdvisoryDirective(
                        action="TETHER",
                        entourage_id=unit.unit_id,
                        source_node_id=None,
                        target_node_id=best_node.node_id,
                        score=best_score,
                        latency_ms=best_latency,
                        twi_orbital_route=unit.orbital_address(best_node),
                        reason=f"Initial Best Fit bind (score={best_score}, latency={best_latency}ms).",
                    )
                )
                continue

            # 4. Automatic Re-Tethering with Hysteresis & Cooldown Protection
            current_score, current_latency = self.score_pair(
                current_node, unit, ignore_self_slot=True
            )
            score_gain = best_score - max(0.0, current_score)
            cooldown_elapsed = (now - unit.last_tether_ts) >= self.cooldown_seconds

            must_evacuate = (
                current_score < 0.0
                or current_latency > self.max_latency_ms
                or current_node.cpu_load > 0.92
            )

            if best_node.node_id != current_node.node_id and (
                must_evacuate or (score_gain >= self.retether_delta_threshold and cooldown_elapsed)
            ):
                old_id = current_node.node_id
                current_node.attached_entourage.remove(unit.unit_id)
                self._bind_unit(unit, best_node, now)
                directives.append(
                    AdvisoryDirective(
                        action="RE_TETHER",
                        entourage_id=unit.unit_id,
                        source_node_id=old_id,
                        target_node_id=best_node.node_id,
                        score=best_score,
                        latency_ms=best_latency,
                        twi_orbital_route=unit.orbital_address(best_node),
                        reason=(
                            f"Evacuated degraded node {old_id}"
                            if must_evacuate
                            else f"Affinity/headroom gain +{score_gain:.3f} exceeded threshold."
                        ),
                    )
                )
            else:
                directives.append(
                    AdvisoryDirective(
                        action="HOLD",
                        entourage_id=unit.unit_id,
                        source_node_id=current_node.node_id,
                        target_node_id=current_node.node_id,
                        score=max(0.0, current_score),
                        latency_ms=current_latency,
                        twi_orbital_route=unit.orbital_address(current_node),
                        reason="Current tether optimal within hysteresis band.",
                    )
                )

        return directives

    @staticmethod
    def _bind_unit(unit: BuxleyEntourage, target: CollectionNode, timestamp: float) -> None:
        if unit.unit_id not in target.attached_entourage:
            target.attached_entourage.append(unit.unit_id)
        unit.current_node_id = target.node_id
        unit.twi_x = target.twi_x
        unit.twi_y = target.twi_y
        unit.last_tether_ts = timestamp