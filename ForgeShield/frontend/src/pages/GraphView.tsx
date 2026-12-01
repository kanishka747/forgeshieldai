import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion } from "framer-motion";
import {
  Info,
  AlertTriangle,
  Users,
  Link2,
  ZoomIn,
  ZoomOut,
  Maximize2,
  Tag,
  RefreshCw,
} from "lucide-react";
import {
  forceSimulation,
  forceLink,
  forceManyBody,
  forceCenter,
  forceCollide,
  forceX,
  forceY,
  type SimulationNodeDatum,
  type SimulationLinkDatum,
} from "d3-force";
import { casesApi, intelligenceApi, type FraudRing, type FraudRingsResponse } from "../api/client";

interface GraphNode extends SimulationNodeDatum {
  id: string;
  label: string;
  type: string;
  color: string;
  risk_flags?: string[];
  x?: number;
  y?: number;
}

interface RawGraphLink {
  source: string | { id: string };
  target: string | { id: string };
  label: string;
  case_id?: string;
  is_risk?: boolean;
}

interface GraphLink {
  source: string;
  target: string;
  label: string;
  case_id?: string;
  is_risk?: boolean;
}

interface Camera {
  x: number;
  y: number;
  scale: number;
}

function drawRoundedRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number
) {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

function truncateLabel(text: string, maxLen = 24): string {
  const single = text.replace(/\s*\n\s*/g, " ").trim();
  return single.length > maxLen ? `${single.slice(0, maxLen - 1)}…` : single;
}

function nodeGlyph(type: string, isFraud: boolean): string {
  if (isFraud) return "!";
  switch ((type || "").toLowerCase()) {
    case "applicant":
      return "A";
    case "employer":
      return "E";
    case "asset":
      return "₹";
    case "editor_fingerprint":
      return "L7";
    case "address":
      return "@";
    default:
      return "•";
  }
}

/**
 * Compute spacious non-overlapping coordinates for nodes in centered world space.
 */
function computeLayout(rawNodes: GraphNode[], rawLinks: GraphLink[]): GraphNode[] {
  if (rawNodes.length === 0) return [];

  // Golden-angle spiral seed prevents overlapping starts across disconnected clusters
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const simNodes: GraphNode[] = rawNodes.map((n, idx) => {
    const angle = idx * goldenAngle;
    const radius = 95 * Math.sqrt(idx + 1);
    return {
      ...n,
      x: Math.cos(angle) * radius * 1.25,
      y: Math.sin(angle) * radius * 0.9,
    };
  });

  const simLinks: Array<SimulationLinkDatum<GraphNode>> = rawLinks.map((l) => ({
    source: l.source,
    target: l.target,
  }));

  const sim = forceSimulation<GraphNode>(simNodes)
    .force(
      "link",
      forceLink<GraphNode, SimulationLinkDatum<GraphNode>>(simLinks)
        .id((d) => d.id)
        .distance(170)
        .strength(0.65)
    )
    .force("charge", forceManyBody().strength(-760).distanceMax(680))
    .force("center", forceCenter(0, 0))
    .force("x", forceX(0).strength(0.055))
    .force("y", forceY(0).strength(0.075))
    .force("collide", forceCollide(66).iterations(3))
    .stop();

  for (let i = 0; i < 320; i++) sim.tick();

  // Anisotropic label-aware de-overlap pass (node labels are wider than tall)
  const minDx = 148;
  const minDy = 92;
  for (let iter = 0; iter < 35; iter++) {
    for (let i = 0; i < simNodes.length; i++) {
      for (let j = i + 1; j < simNodes.length; j++) {
        const a = simNodes[i];
        const b = simNodes[j];
        let dx = (b.x ?? 0) - (a.x ?? 0);
        let dy = (b.y ?? 0) - (a.y ?? 0);
        if (Math.abs(dx) < 0.01 && Math.abs(dy) < 0.01) {
          dx = 1;
          dy = 0.5;
        }
        const nx = Math.abs(dx) / minDx;
        const ny = Math.abs(dy) / minDy;
        const dist = Math.hypot(nx, ny);
        if (dist < 1.0 && dist > 0) {
          const push = (1.0 - dist) * 0.52;
          const ux = (dx / Math.max(Math.abs(dx), 1e-3)) * Math.min(Math.abs(dx), minDx) * push * 0.35 + (dx >= 0 ? 1 : -1) * minDx * push * 0.25;
          const uy = (dy / Math.max(Math.abs(dy), 1e-3)) * Math.min(Math.abs(dy), minDy) * push * 0.35 + (dy >= 0 ? 1 : -1) * minDy * push * 0.25;
          a.x = (a.x ?? 0) - ux;
          a.y = (a.y ?? 0) - uy;
          b.x = (b.x ?? 0) + ux;
          b.y = (b.y ?? 0) + uy;
        }
      }
    }
  }

  return simNodes;
}

export default function GraphView() {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [links, setLinks] = useState<GraphLink[]>([]);
  const [viewport, setViewport] = useState({ width: 920, height: 640 });
  const [camera, setCamera] = useState<Camera>({ x: 460, y: 320, scale: 1 });

  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [showAllEdgeLabels, setShowAllEdgeLabels] = useState(false);

  const [loading, setLoading] = useState(true);
  const [fraudRings, setFraudRings] = useState<FraudRing[]>([]);
  const [ringsLoading, setRingsLoading] = useState(true);
  const [expandedRing, setExpandedRing] = useState<string | null>(null);
  const [spotlightIds, setSpotlightIds] = useState<Set<string>>(new Set());
  const [themeKey, setThemeKey] = useState(0);

  // Drag state stored in ref to avoid jitter during pointer moves
  const dragRef = useRef<{
    mode: "none" | "pan" | "node";
    nodeId?: string;
    startClientX: number;
    startClientY: number;
    moved: boolean;
    camStart: Camera;
  }>({ mode: "none", startClientX: 0, startClientY: 0, moved: false, camStart: { x: 0, y: 0, scale: 1 } });

  const fitToViewport = useCallback(
    (targetNodes: GraphNode[], vpWidth: number, vpHeight: number) => {
      if (targetNodes.length === 0) return;
      let minX = Infinity;
      let maxX = -Infinity;
      let minY = Infinity;
      let maxY = -Infinity;
      targetNodes.forEach((n) => {
        const x = n.x ?? 0;
        const y = n.y ?? 0;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      });
      // Account for node circles + labels + top fraud pill padding
      const padX = 110;
      const padY = 95;
      const worldW = Math.max(240, maxX - minX + padX * 2);
      const worldH = Math.max(200, maxY - minY + padY * 2);
      const scale = Math.min(1.18, Math.max(0.42, Math.min(vpWidth / worldW, vpHeight / worldH)));
      const cx = (minX + maxX) / 2;
      const cy = (minY + maxY) / 2;
      setCamera({
        x: vpWidth / 2 - cx * scale,
        y: vpHeight / 2 - cy * scale,
        scale,
      });
    },
    []
  );

  // Observe container resize so canvas stays sharp & properly framed
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const updateSize = () => {
      const rect = el.getBoundingClientRect();
      if (rect.width > 100 && rect.height > 100) {
        setViewport({ width: Math.round(rect.width), height: Math.round(rect.height) });
      }
    };
    updateSize();
    const ro = new ResizeObserver(updateSize);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Re-render canvas cleanly whenever light/dark theme flips
  useEffect(() => {
    const obs = new MutationObserver(() => setThemeKey((k) => k + 1));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);

  // Load graph data from backend cases
  useEffect(() => {
    const load = async () => {
      try {
        const c = await casesApi.list();
        const allNodes: Map<string, GraphNode> = new Map();
        const linkMap: Map<string, GraphLink> = new Map();

        c.forEach((caseItem) => {
          if (caseItem.analysis?.graph_data) {
            (caseItem.analysis.graph_data.nodes as GraphNode[]).forEach((n) => {
              const existing = allNodes.get(n.id);
              const mergedFlags = Array.from(new Set([...(existing?.risk_flags || []), ...(n.risk_flags || [])]));
              const isFraud = existing?.color === "#EF4444" || n.color === "#EF4444" || mergedFlags.length > 0;
              allNodes.set(n.id, {
                ...(existing || {}),
                ...n,
                risk_flags: mergedFlags,
                color: isFraud ? "#EF4444" : n.color,
              });
            });
            (caseItem.analysis.graph_data.links as RawGraphLink[]).forEach((l) => {
              const src = typeof l.source === "string" ? l.source : l.source?.id;
              const tgt = typeof l.target === "string" ? l.target : l.target?.id;
              const key = `${src}|${l.label}|${tgt}`;
              const prev = linkMap.get(key);
              linkMap.set(key, {
                source: src,
                target: tgt,
                label: l.label,
                case_id: l.case_id,
                is_risk: Boolean(prev?.is_risk || l.is_risk),
              });
            });
          }
        });

        const allLinks = Array.from(linkMap.values());
        const positioned = computeLayout(Array.from(allNodes.values()), allLinks);
        setNodes(positioned);
        setLinks(allLinks);
      } catch (e) {
        console.error(e);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  // Auto-fit once nodes load or viewport changes initially
  const hasAutoFittedRef = useRef(false);
  useEffect(() => {
    if (nodes.length > 0 && !hasAutoFittedRef.current) {
      hasAutoFittedRef.current = true;
      fitToViewport(nodes, viewport.width, viewport.height);
    }
  }, [nodes, viewport.width, viewport.height, fitToViewport]);

  // Load fraud rings
  useEffect(() => {
    intelligenceApi
      .fraudRings()
      .then((data: FraudRingsResponse) => setFraudRings(data.fraud_rings || []))
      .catch(console.error)
      .finally(() => setRingsLoading(false));
  }, []);

  // Precompute pair counts so parallel edges curve cleanly instead of overlapping
  const linkOffsets = useMemo(() => {
    const pairBuckets = new Map<string, number[]>();
    links.forEach((l, idx) => {
      const a = l.source;
      const b = l.target;
      const key = a < b ? `${a}::${b}` : `${b}::${a}`;
      const arr = pairBuckets.get(key) || [];
      arr.push(idx);
      pairBuckets.set(key, arr);
    });
    const offsets = new Map<number, number>();
    pairBuckets.forEach((indices) => {
      const n = indices.length;
      indices.forEach((edgeIdx, k) => {
        if (n === 1) {
          offsets.set(edgeIdx, 18); // subtle curve on single edges for cleaner routing
        } else {
          const step = (k - (n - 1) / 2) * 34;
          offsets.set(edgeIdx, step === 0 ? 18 : step);
        }
      });
    });
    return offsets;
  }, [links]);

  // Active neighborhood for hover/selected focus
  const focusNeighbors = useMemo(() => {
    const activeId = hoveredNodeId || selectedNode?.id || null;
    if (!activeId) return null;
    const set = new Set<string>([activeId]);
    links.forEach((l) => {
      if (l.source === activeId) set.add(l.target);
      if (l.target === activeId) set.add(l.source);
    });
    return set;
  }, [hoveredNodeId, selectedNode, links]);

  // HiDPI Canvas Renderer
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || nodes.length === 0) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = viewport.width;
    const h = viewport.height;
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }

    const isDark = document.documentElement.getAttribute("data-theme") !== "light";
    const bgColor = isDark ? "#090f1d" : "#f8fafc";
    const dotColor = isDark ? "rgba(148, 163, 184, 0.14)" : "rgba(100, 116, 139, 0.18)";
    const labelTextColor = isDark ? "#f1f5f9" : "#0f172a";
    const labelPillBg = isDark ? "rgba(15, 23, 42, 0.88)" : "rgba(255, 255, 255, 0.92)";
    const labelPillBorder = isDark ? "rgba(148, 163, 184, 0.22)" : "rgba(148, 163, 184, 0.38)";
    const edgePillBg = isDark ? "rgba(15, 23, 42, 0.92)" : "rgba(255, 255, 255, 0.94)";
    const nodeRingColor = isDark ? "#0f172a" : "#ffffff";

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = bgColor;
    ctx.fillRect(0, 0, w, h);

    // Architectural subtle dot grid in world coordinates
    const gridSpacing = 36 * camera.scale;
    if (gridSpacing >= 12) {
      const startX = ((camera.x % gridSpacing) + gridSpacing) % gridSpacing;
      const startY = ((camera.y % gridSpacing) + gridSpacing) % gridSpacing;
      ctx.fillStyle = dotColor;
      for (let gx = startX; gx < w; gx += gridSpacing) {
        for (let gy = startY; gy < h; gy += gridSpacing) {
          ctx.fillRect(gx - 0.8, gy - 0.8, 1.6, 1.6);
        }
      }
    }

    // Enter world coordinate space
    ctx.save();
    ctx.translate(camera.x, camera.y);
    ctx.scale(camera.scale, camera.scale);

    const nodeMap = new Map(nodes.map((n) => [n.id, n]));
    const activeFocusId = hoveredNodeId || selectedNode?.id || null;

    // 1. Draw Curved Edges + Arrowheads + Pill Labels
    links.forEach((link, idx) => {
      const src = nodeMap.get(link.source);
      const tgt = nodeMap.get(link.target);
      if (!src || !tgt || src.x === undefined || src.y === undefined || tgt.x === undefined || tgt.y === undefined) {
        return;
      }

      const isSpotlightActive = spotlightIds.size > 0;
      const inSpotlight = isSpotlightActive && (spotlightIds.has(src.id) || spotlightIds.has(tgt.id));
      const inFocus = !activeFocusId || link.source === activeFocusId || link.target === activeFocusId;
      const isFraudEdge = Boolean(link.is_risk || src.color === "#EF4444" || tgt.color === "#EF4444");
      const dimmed = (isSpotlightActive && !inSpotlight) || (Boolean(activeFocusId) && !inFocus);

      const dx = tgt.x - src.x;
      const dy = tgt.y - src.y;
      const len = Math.max(1, Math.hypot(dx, dy));
      const nx = -dy / len;
      const ny = dx / len;
      const curveOffset = linkOffsets.get(idx) ?? 18;
      const cpx = (src.x + tgt.x) / 2 + nx * curveOffset;
      const cpy = (src.y + tgt.y) / 2 + ny * curveOffset;

      // Tangent near target (quadratic derivative at t=1 points from control point to tgt)
      const tdx = tgt.x - cpx;
      const tdy = tgt.y - cpy;
      const endAngle = Math.atan2(tdy, tdx);
      const nodeRadius = 18;
      const tipX = tgt.x - Math.cos(endAngle) * (nodeRadius + 3);
      const tipY = tgt.y - Math.sin(endAngle) * (nodeRadius + 3);

      ctx.save();
      if (dimmed) ctx.globalAlpha = 0.14;

      ctx.beginPath();
      if (isFraudEdge) ctx.setLineDash([6, 4]);
      ctx.moveTo(src.x, src.y);
      ctx.quadraticCurveTo(cpx, cpy, tipX, tipY);
      ctx.strokeStyle = isFraudEdge
        ? isDark
          ? "rgba(248, 113, 113, 0.85)"
          : "rgba(220, 38, 38, 0.80)"
        : isDark
        ? "rgba(96, 165, 250, 0.52)"
        : "rgba(37, 99, 235, 0.48)";
      ctx.lineWidth = !dimmed && activeFocusId && inFocus ? 2.5 : isFraudEdge ? 2.0 : 1.5;
      ctx.stroke();

      // Arrowhead
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(tipX, tipY);
      ctx.lineTo(tipX - 8 * Math.cos(endAngle - Math.PI / 6.5), tipY - 8 * Math.sin(endAngle - Math.PI / 6.5));
      ctx.lineTo(tipX - 8 * Math.cos(endAngle + Math.PI / 6.5), tipY - 8 * Math.sin(endAngle + Math.PI / 6.5));
      ctx.closePath();
      ctx.fillStyle = isFraudEdge ? "#EF4444" : "#3B82F6";
      ctx.fill();

      // Clean pill-backed edge label (shown on focus, spotlight, fraud edges when zoomed, or toggle)
      const showLabel =
        !dimmed &&
        (showAllEdgeLabels ||
          (activeFocusId && inFocus) ||
          (isSpotlightActive && inSpotlight) ||
          (isFraudEdge && camera.scale >= 0.72));

      if (showLabel) {
        // Quadratic midpoint B(0.5)
        const mx = 0.25 * src.x + 0.5 * cpx + 0.25 * tgt.x;
        const my = 0.25 * src.y + 0.5 * cpy + 0.25 * tgt.y;
        const label = link.label.replace(/_/g, " ");
        ctx.font = "600 9px Inter, system-ui, sans-serif";
        const tw = ctx.measureText(label).width;
        const pw = tw + 10;
        const ph = 15;
        ctx.fillStyle = edgePillBg;
        drawRoundedRect(ctx, mx - pw / 2, my - ph / 2, pw, ph, 5);
        ctx.fill();
        ctx.strokeStyle = isFraudEdge ? "rgba(239,68,68,0.45)" : labelPillBorder;
        ctx.lineWidth = 0.8;
        ctx.stroke();

        ctx.fillStyle = isFraudEdge ? (isDark ? "#fca5a5" : "#dc2626") : isDark ? "#cbd5e1" : "#334155";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(label, mx, my + 0.5);
      }

      ctx.restore();
    });

    // 2. Draw Nodes (non-focused first, hovered/selected on top so labels never clip under neighbors)
    const sortedNodes = [...nodes].sort((a, b) => {
      const rank = (n: GraphNode) =>
        n.id === hoveredNodeId ? 3 : n.id === selectedNode?.id ? 2 : n.color === "#EF4444" ? 1 : 0;
      return rank(a) - rank(b);
    });

    sortedNodes.forEach((node) => {
      if (node.x === undefined || node.y === undefined) return;
      const isSelected = selectedNode?.id === node.id;
      const isHovered = hoveredNodeId === node.id;
      const isFraudNode = node.color === "#EF4444" || (node.risk_flags && node.risk_flags.length > 0);
      const spotDimmed = spotlightIds.size > 0 && !spotlightIds.has(node.id);
      const focusDimmed = focusNeighbors !== null && !focusNeighbors.has(node.id);
      const dimmed = spotDimmed || focusDimmed;

      const r = isHovered || isSelected ? 20 : isFraudNode ? 18 : 16;

      ctx.save();
      if (dimmed) ctx.globalAlpha = 0.18;

      // Ambient glow / risk ring
      if ((isFraudNode || isSelected || isHovered) && !dimmed) {
        ctx.beginPath();
        ctx.arc(node.x, node.y, r + 8, 0, Math.PI * 2);
        ctx.fillStyle = isFraudNode ? "rgba(239, 68, 68, 0.18)" : `${node.color}28`;
        ctx.fill();
        if (isFraudNode) {
          ctx.strokeStyle = "rgba(239, 68, 68, 0.55)";
          ctx.lineWidth = 1.4;
          ctx.stroke();
        }
      }

      // Main circle with subtle elevation shadow
      ctx.shadowColor = isDark ? "rgba(0,0,0,0.55)" : "rgba(15,23,42,0.18)";
      ctx.shadowBlur = isHovered || isSelected ? 14 : 7;
      ctx.shadowOffsetY = 3;

      ctx.beginPath();
      ctx.arc(node.x, node.y, r, 0, Math.PI * 2);
      ctx.fillStyle = node.color;
      ctx.fill();

      ctx.shadowColor = "transparent";
      ctx.strokeStyle = isSelected || isHovered ? "#ffffff" : nodeRingColor;
      ctx.lineWidth = isSelected || isHovered ? 2.6 : 2.0;
      ctx.stroke();

      // Category glyph inside node
      ctx.fillStyle = "#ffffff";
      ctx.font = "700 10px Inter, system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(nodeGlyph(node.type, Boolean(isFraudNode)), node.x, node.y + 0.5);

      // Risk pill badge above flagged nodes
      if (isFraudNode && !dimmed) {
        const tag = node.risk_flags?.[0]
          ? `▲ ${node.risk_flags[0].replace(/_/g, " ")}`
          : "▲ FRAUD RISK";
        ctx.font = "700 8.5px Inter, system-ui, sans-serif";
        const bw = ctx.measureText(tag).width + 12;
        const bh = 16;
        const bx = node.x - bw / 2;
        const by = node.y - r - 24;
        ctx.fillStyle = isDark ? "rgba(127, 29, 29, 0.92)" : "rgba(254, 226, 226, 0.96)";
        drawRoundedRect(ctx, bx, by, bw, bh, 8);
        ctx.fill();
        ctx.strokeStyle = "rgba(239, 68, 68, 0.7)";
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.fillStyle = isDark ? "#fecaca" : "#b91c1c";
        ctx.fillText(tag, node.x, by + bh / 2 + 0.5);
      }

      // Pill-backed node label below circle
      const displayLabel = isHovered || isSelected ? node.label.replace(/\n/g, " ") : truncateLabel(node.label, 23);
      ctx.font = `${isSelected || isHovered || isFraudNode ? "700" : "600"} 11px Inter, system-ui, sans-serif`;
      const lw = ctx.measureText(displayLabel).width + 14;
      const lh = 20;
      const lx = node.x - lw / 2;
      const ly = node.y + r + 7;

      ctx.fillStyle = labelPillBg;
      drawRoundedRect(ctx, lx, ly, lw, lh, 6);
      ctx.fill();
      ctx.strokeStyle = isSelected || isHovered ? node.color : isFraudNode ? "rgba(239,68,68,0.45)" : labelPillBorder;
      ctx.lineWidth = isSelected || isHovered ? 1.4 : 0.9;
      ctx.stroke();

      ctx.fillStyle = labelTextColor;
      ctx.fillText(displayLabel, node.x, ly + lh / 2 + 0.5);

      ctx.restore();
    });

    ctx.restore();
  }, [
    nodes,
    links,
    viewport,
    camera,
    selectedNode,
    hoveredNodeId,
    spotlightIds,
    focusNeighbors,
    linkOffsets,
    showAllEdgeLabels,
    themeKey,
  ]);

  // Convert pointer position to world coordinates
  const screenToWorld = (clientX: number, clientY: number) => {
    const canvas = canvasRef.current;
    if (!canvas) return { wx: 0, wy: 0 };
    const rect = canvas.getBoundingClientRect();
    const sx = clientX - rect.left;
    const sy = clientY - rect.top;
    return {
      wx: (sx - camera.x) / camera.scale,
      wy: (sy - camera.y) / camera.scale,
    };
  };

  const findNodeAt = (wx: number, wy: number): GraphNode | null => {
    for (let i = nodes.length - 1; i >= 0; i--) {
      const n = nodes[i];
      if (n.x === undefined || n.y === undefined) continue;
      if (Math.hypot(wx - n.x, wy - n.y) <= 22) return n;
    }
    return null;
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const { wx, wy } = screenToWorld(e.clientX, e.clientY);
    const hit = findNodeAt(wx, wy);
    dragRef.current = {
      mode: hit ? "node" : "pan",
      nodeId: hit?.id,
      startClientX: e.clientX,
      startClientY: e.clientY,
      moved: false,
      camStart: { ...camera },
    };
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const d = dragRef.current;
    if (d.mode === "none") {
      const { wx, wy } = screenToWorld(e.clientX, e.clientY);
      const hit = findNodeAt(wx, wy);
      setHoveredNodeId(hit?.id || null);
      return;
    }

    const dx = e.clientX - d.startClientX;
    const dy = e.clientY - d.startClientY;
    if (Math.hypot(dx, dy) > 4) d.moved = true;

    if (d.mode === "pan") {
      setCamera({
        x: d.camStart.x + dx,
        y: d.camStart.y + dy,
        scale: d.camStart.scale,
      });
    } else if (d.mode === "node" && d.nodeId) {
      const { wx, wy } = screenToWorld(e.clientX, e.clientY);
      setNodes((prev) =>
        prev.map((n) => (n.id === d.nodeId ? { ...n, x: wx, y: wy } : n))
      );
    }
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const d = dragRef.current;
    if (!d.moved) {
      const { wx, wy } = screenToWorld(e.clientX, e.clientY);
      const hit = findNodeAt(wx, wy);
      if (hit) {
        setSelectedNode((prev) => (prev?.id === hit.id ? null : hit));
      } else {
        setSelectedNode(null);
      }
    }
    dragRef.current.mode = "none";
  };

  // Non-passive wheel listener so zooming over the canvas doesn't scroll the page
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const sx = e.clientX - rect.left;
      const sy = e.clientY - rect.top;
      const zoomFactor = e.deltaY < 0 ? 1.1 : 0.9;
      setCamera((prev) => {
        const nextScale = Math.min(2.4, Math.max(0.35, prev.scale * zoomFactor));
        const ratio = nextScale / prev.scale;
        return {
          scale: nextScale,
          x: sx - (sx - prev.x) * ratio,
          y: sy - (sy - prev.y) * ratio,
        };
      });
    };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, [loading]);

  const handleReLayout = () => {
    const fresh = computeLayout(nodes, links);
    setNodes(fresh);
    fitToViewport(fresh, viewport.width, viewport.height);
  };

  const zoomStep = (factor: number) => {
    const cx = viewport.width / 2;
    const cy = viewport.height / 2;
    setCamera((prev) => {
      const nextScale = Math.min(2.4, Math.max(0.35, prev.scale * factor));
      const ratio = nextScale / prev.scale;
      return {
        scale: nextScale,
        x: cx - (cx - prev.x) * ratio,
        y: cy - (cy - prev.y) * ratio,
      };
    });
  };

  return (
    <div>
      <div style={{ marginBottom: 24 }}>
        <h1 className="page-title">
          Relationship <span className="gradient-text">Intelligence</span>
        </h1>
        <p style={{ color: "var(--text-secondary)", marginTop: 6 }}>
          Entity graph — applicants, employers, assets, and guarantor relationships
        </p>
      </div>

      {/* Legend */}
      <div style={{ display: "flex", gap: 16, marginBottom: 16, flexWrap: "wrap", alignItems: "center" }}>
        {[
          { color: "#3B82F6", label: "Applicant" },
          { color: "#10B981", label: "Employer" },
          { color: "#F59E0B", label: "Asset (Collateral)" },
          { color: "#EF4444", label: "Conflict / Risk" },
        ].map(({ color, label }) => (
          <div key={label} style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ width: 11, height: 11, borderRadius: "50%", background: color, boxShadow: `0 0 8px ${color}66` }} />
            <span style={{ fontSize: 12, color: "var(--text-secondary)", fontWeight: 500 }}>{label}</span>
          </div>
        ))}
        {spotlightIds.size > 0 && (
          <button
            onClick={() => {
              setSpotlightIds(new Set());
              setExpandedRing(null);
            }}
            style={{
              marginLeft: "auto",
              fontSize: 11,
              fontWeight: 700,
              padding: "4px 10px",
              borderRadius: 6,
              background: "rgba(239, 68, 68, 0.12)",
              color: "var(--reject)",
              border: "1px solid rgba(239, 68, 68, 0.3)",
              cursor: "pointer",
            }}
          >
            Clear Ring Spotlight
          </button>
        )}
      </div>

      <div className="grid-3" style={{ gridTemplateColumns: "1fr 320px", alignItems: "start" }}>
        {/* Graph Canvas Container */}
        <div
          ref={containerRef}
          className="card"
          style={{
            padding: 0,
            overflow: "hidden",
            position: "relative",
            height: 640,
            borderRadius: 14,
          }}
        >
          {loading ? (
            <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "center" }}>
              <div className="spinner" style={{ margin: "0 auto 12px" }} />
              <div style={{ color: "var(--text-muted)" }}>Building relationship graph…</div>
            </div>
          ) : (
            <>
              <canvas
                ref={canvasRef}
                onPointerDown={handlePointerDown}
                onPointerMove={handlePointerMove}
                onPointerUp={handlePointerUp}
                style={{
                  width: "100%",
                  height: "100%",
                  display: "block",
                  cursor: hoveredNodeId ? "grab" : "move",
                  touchAction: "none",
                }}
              />

              {/* Floating Top-Right Graph Controls */}
              <div
                style={{
                  position: "absolute",
                  top: 12,
                  right: 12,
                  display: "flex",
                  gap: 6,
                  padding: 6,
                  borderRadius: 10,
                  background: "var(--bg-card)",
                  border: "1px solid var(--border-subtle)",
                  boxShadow: "var(--shadow-card)",
                  zIndex: 10,
                }}
              >
                <button
                  type="button"
                  title="Zoom In"
                  onClick={() => zoomStep(1.2)}
                  style={{
                    width: 30,
                    height: 30,
                    borderRadius: 7,
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-subtle)",
                    color: "var(--text-primary)",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <ZoomIn size={14} />
                </button>
                <button
                  type="button"
                  title="Zoom Out"
                  onClick={() => zoomStep(0.84)}
                  style={{
                    width: 30,
                    height: 30,
                    borderRadius: 7,
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-subtle)",
                    color: "var(--text-primary)",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <ZoomOut size={14} />
                </button>
                <button
                  type="button"
                  title="Fit Graph to Screen"
                  onClick={() => fitToViewport(nodes, viewport.width, viewport.height)}
                  style={{
                    width: 30,
                    height: 30,
                    borderRadius: 7,
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-subtle)",
                    color: "var(--text-primary)",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <Maximize2 size={14} />
                </button>
                <button
                  type="button"
                  title={showAllEdgeLabels ? "Smart Edge Labels" : "Show All Edge Labels"}
                  onClick={() => setShowAllEdgeLabels((v) => !v)}
                  style={{
                    height: 30,
                    padding: "0 9px",
                    borderRadius: 7,
                    border: `1px solid ${showAllEdgeLabels ? "var(--indigo)" : "var(--border-subtle)"}`,
                    background: showAllEdgeLabels ? "var(--indigo)" : "var(--bg-subtle)",
                    color: showAllEdgeLabels ? "white" : "var(--text-secondary)",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    gap: 5,
                    fontSize: 11,
                    fontWeight: 600,
                  }}
                >
                  <Tag size={12} /> Labels
                </button>
                <button
                  type="button"
                  title="Re-run Force Layout"
                  onClick={handleReLayout}
                  style={{
                    width: 30,
                    height: 30,
                    borderRadius: 7,
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-subtle)",
                    color: "var(--text-primary)",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <RefreshCw size={13} />
                </button>
              </div>

              {/* Subtle Bottom Hint Pill */}
              <div
                style={{
                  position: "absolute",
                  bottom: 12,
                  left: 12,
                  fontSize: 11,
                  color: "var(--text-muted)",
                  background: "var(--bg-card)",
                  border: "1px solid var(--border-subtle)",
                  padding: "4px 10px",
                  borderRadius: 999,
                  pointerEvents: "none",
                }}
              >
                Hover node for neighborhood · Drag nodes or canvas · Scroll to zoom ({Math.round(camera.scale * 100)}%)
              </div>
            </>
          )}
        </div>

        {/* Side panel */}
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {selectedNode ? (
            <motion.div className="card" initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
                <div style={{ width: 12, height: 12, borderRadius: "50%", background: selectedNode.color }} />
                <div style={{ fontWeight: 700 }}>{selectedNode.label.replace(/\n/g, " ")}</div>
              </div>
              <div className={`verdict-badge ${selectedNode.type}`} style={{ marginBottom: 12 }}>
                {selectedNode.type.toUpperCase()}
              </div>
              <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                <div>
                  Node ID: <span className="text-mono">{selectedNode.id}</span>
                </div>
              </div>

              {/* Related links */}
              <div style={{ marginTop: 14 }}>
                <div style={{ fontWeight: 600, fontSize: 12, marginBottom: 8, color: "var(--text-secondary)" }}>
                  RELATIONSHIPS
                </div>
                {links
                  .filter((l) => l.source === selectedNode.id || l.target === selectedNode.id)
                  .map((l, i) => {
                    const otherId = l.source === selectedNode.id ? l.target : l.source;
                    const otherNode = nodes.find((n) => n.id === otherId);
                    return (
                      <div
                        key={i}
                        style={{
                          fontSize: 12,
                          padding: "6px 0",
                          borderBottom: "1px solid var(--border-subtle)",
                          color: l.is_risk ? "var(--reject)" : "var(--text-secondary)",
                        }}
                      >
                        {l.source === selectedNode.id ? "→" : "←"}{" "}
                        <span className="text-mono" style={{ fontWeight: 700 }}>
                          {l.label}
                        </span>{" "}
                        <span>({otherNode?.label.replace(/\n/g, " ") || otherId})</span>
                      </div>
                    );
                  })}
              </div>
            </motion.div>
          ) : (
            <div className="card">
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
                <Info size={16} color="var(--indigo-light)" />
                <span style={{ fontWeight: 600, fontSize: 14 }}>Graph Guide</span>
              </div>
              <div style={{ fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.7 }}>
                Hover any node to isolate its relationship links, or click to inspect full entity details.
                <br />
                <br />
                Red nodes indicate conflicts (double pledging, shell companies). Circular relationships may indicate coordinated fraud.
              </div>
            </div>
          )}

          <div className="card">
            <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 12 }}>Graph Stats</div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              {[
                { label: "Entities", value: nodes.length },
                { label: "Relationships", value: links.length },
                { label: "Applicants", value: nodes.filter((n) => n.type === "applicant").length },
                { label: "Assets", value: nodes.filter((n) => n.type === "asset").length },
              ].map(({ label, value }) => (
                <div key={label} style={{ textAlign: "center", padding: "10px 0", background: "var(--bg-surface)", borderRadius: 8 }}>
                  <div style={{ fontSize: 22, fontWeight: 800 }}>{value}</div>
                  <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{label}</div>
                </div>
              ))}
            </div>
          </div>

          {/* Fraud Rings Panel */}
          <div className="card" style={{ padding: 0, overflow: "hidden" }}>
            <div
              style={{
                padding: "14px 16px",
                borderBottom: "1px solid var(--border-subtle)",
                display: "flex",
                alignItems: "center",
                gap: 8,
              }}
            >
              <AlertTriangle size={15} color="var(--reject)" />
              <span style={{ fontWeight: 700, fontSize: 13 }}>Fraud Ring Detection</span>
              {!ringsLoading && fraudRings.length > 0 && (
                <span
                  style={{
                    marginLeft: "auto",
                    padding: "2px 8px",
                    borderRadius: 20,
                    background: "rgba(239,68,68,0.15)",
                    color: "var(--reject)",
                    fontSize: 11,
                    fontWeight: 700,
                  }}
                >
                  {fraudRings.length} RING{fraudRings.length > 1 ? "S" : ""}
                </span>
              )}
            </div>
            <div style={{ padding: "10px 16px 14px" }}>
              {ringsLoading ? (
                <div style={{ color: "var(--text-muted)", fontSize: 12, padding: "8px 0" }}>Scanning for fraud rings…</div>
              ) : fraudRings.length === 0 ? (
                <div style={{ fontSize: 12, color: "var(--text-muted)", padding: "8px 0", lineHeight: 1.6 }}>
                  No cross-case fraud rings detected. Analyze more cases to enable network-level detection.
                </div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {fraudRings.slice(0, 5).map((ring) => (
                    <div
                      key={ring.ring_id}
                      onClick={() => {
                        const next = expandedRing === ring.ring_id ? null : ring.ring_id;
                        setExpandedRing(next);
                        if (next) {
                          const linkedApplicants = new Set(
                            nodes
                              .filter(
                                (n) =>
                                  ring.cases.some((rc) => n.label.toLowerCase().includes(rc.applicant_name.toLowerCase())) ||
                                  n.label.toUpperCase().includes(ring.shared_entity.toUpperCase())
                              )
                              .map((n) => n.id)
                          );
                          setSpotlightIds(linkedApplicants);
                        } else {
                          setSpotlightIds(new Set());
                        }
                      }}
                      style={{
                        borderRadius: 8,
                        cursor: "pointer",
                        overflow: "hidden",
                        border: `1px solid ${ring.severity === "HIGH" ? "rgba(239,68,68,0.3)" : "rgba(245,158,11,0.3)"}`,
                        background: ring.severity === "HIGH" ? "rgba(239,68,68,0.05)" : "rgba(245,158,11,0.05)",
                      }}
                    >
                      <div style={{ padding: "8px 10px", display: "flex", alignItems: "center", gap: 8 }}>
                        {ring.ring_type === "SHARED_EMPLOYER" ? (
                          <Users size={12} color={ring.severity === "HIGH" ? "var(--reject)" : "var(--hold)"} />
                        ) : ring.ring_type === "LOAN_STACKING" ? (
                          <Link2 size={12} color="var(--reject)" />
                        ) : (
                          <AlertTriangle size={12} color="var(--hold)" />
                        )}
                        <div style={{ flex: 1, minWidth: 0 }}>
                          <div style={{ fontSize: 12, fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                            {ring.ring_type_label}
                          </div>
                          <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
                            {ring.case_count} cases · {ring.shared_entity.slice(0, 22)}
                          </div>
                        </div>
                        <span
                          style={{
                            fontSize: 10,
                            fontWeight: 700,
                            padding: "2px 6px",
                            borderRadius: 10,
                            background: ring.severity === "HIGH" ? "rgba(239,68,68,0.2)" : "rgba(245,158,11,0.2)",
                            color: ring.severity === "HIGH" ? "var(--reject)" : "var(--hold)",
                          }}
                        >
                          {ring.severity}
                        </span>
                      </div>
                      {expandedRing === ring.ring_id && (
                        <div style={{ padding: "0 10px 10px", borderTop: "1px solid var(--border-subtle)" }}>
                          <div style={{ fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.5, margin: "8px 0" }}>
                            {ring.description}
                          </div>
                          <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 600, marginBottom: 4 }}>LINKED CASES</div>
                          {ring.cases.slice(0, 3).map((c) => (
                            <div key={c.case_id} style={{ fontSize: 11, display: "flex", justifyContent: "space-between", padding: "3px 0" }}>
                              <span className="text-mono" style={{ color: "var(--text-primary)" }}>
                                {c.case_id}
                              </span>
                              <span style={{ color: "var(--text-muted)" }}>{c.applicant_name}</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
