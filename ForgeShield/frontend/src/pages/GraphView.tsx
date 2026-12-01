import { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { Info, AlertTriangle, Users, Link2 } from "lucide-react";
import { forceSimulation, forceLink, forceManyBody, forceCenter, forceCollide } from "d3-force";
import { casesApi, intelligenceApi, type FraudRing } from "../api/client";

interface GraphNode {
  id: string;
  label: string;
  type: string;
  color: string;
  risk_flags?: string[];
  x?: number;
  y?: number;
}
interface GraphLink {
  source: string;
  target: string;
  label: string;
  case_id?: string;
  is_risk?: boolean;
}

export default function GraphView() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [links, setLinks] = useState<GraphLink[]>([]);
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [loading, setLoading] = useState(true);
  const [fraudRings, setFraudRings] = useState<FraudRing[]>([]);
  const [ringsLoading, setRingsLoading] = useState(true);
  const [expandedRing, setExpandedRing] = useState<string | null>(null);
  const [spotlightIds, setSpotlightIds] = useState<Set<string>>(new Set());

  useEffect(() => {
    const load = async () => {
      try {
        const c = await casesApi.list();

        // Aggregate and deduplicate all graph data from all analyzed cases
        const allNodes: Map<string, GraphNode> = new Map();
        const linkMap: Map<string, GraphLink> = new Map();

        c.forEach(caseItem => {
          if (caseItem.analysis?.graph_data) {
            caseItem.analysis.graph_data.nodes.forEach((n: any) => {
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
            caseItem.analysis.graph_data.links.forEach((l: any) => {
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
        const nodeArr = Array.from(allNodes.values());

        // Run deterministic d3-force layout for clean cluster separation
        const simNodes = nodeArr.map(n => ({ ...n }));
        const simLinks = allLinks.map(l => ({ ...l }));

        const sim = forceSimulation(simNodes as any)
          .force("link", forceLink(simLinks as any).id((d: any) => d.id).distance(135).strength(0.8))
          .force("charge", forceManyBody().strength(-420))
          .force("center", forceCenter(460, 320))
          .force("collide", forceCollide(48))
          .stop();

        for (let i = 0; i < 220; i++) sim.tick();

        // Clamp within canvas padding
        simNodes.forEach((n: any) => {
          n.x = Math.max(70, Math.min(850, n.x || 460));
          n.y = Math.max(60, Math.min(570, n.y || 320));
        });

        setNodes(simNodes);
        setLinks(allLinks);
      } catch (e) {
        console.error(e);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  // Load fraud rings
  useEffect(() => {
    intelligenceApi.fraudRings()
      .then((data: any) => setFraudRings(data.fraud_rings))
      .catch(console.error)
      .finally(() => setRingsLoading(false));
  }, []);

  // Enhanced canvas renderer with fraud-risk highlighting & arrowheads
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || nodes.length === 0) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const isDark = document.documentElement.getAttribute("data-theme") !== "light";
    const labelTextColor = isDark ? "#f1f5f9" : "#0f172a";
    const edgeLabelColor = isDark ? "rgba(203,213,225,0.75)" : "rgba(51,65,85,0.85)";
    const nodeMap = new Map(nodes.map(n => [n.id, n]));

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // Draw links with directional arrowheads
    links.forEach(link => {
      const src = nodeMap.get(typeof link.source === "string" ? link.source : (link.source as any).id);
      const tgt = nodeMap.get(typeof link.target === "string" ? link.target : (link.target as any).id);
      if (!src || !tgt || !src.x || !src.y || !tgt.x || !tgt.y) return;

      const involvesSpotlight = spotlightIds.size > 0 && (spotlightIds.has(src.id) || spotlightIds.has(tgt.id));
      const isFraudEdge = Boolean(link.is_risk || src.color === "#EF4444" || tgt.color === "#EF4444");
      const dimmed = spotlightIds.size > 0 && !involvesSpotlight;

      ctx.save();
      ctx.beginPath();
      if (isFraudEdge) ctx.setLineDash([6, 4]);
      ctx.moveTo(src.x, src.y);
      ctx.lineTo(tgt.x, tgt.y);
      ctx.strokeStyle = dimmed
        ? "rgba(148,163,184,0.12)"
        : isFraudEdge
        ? "rgba(239,68,68,0.75)"
        : "rgba(37,99,235,0.45)";
      ctx.lineWidth = isFraudEdge ? 2.2 : 1.5;
      ctx.stroke();

      // Arrowhead near target node
      const angle = Math.atan2(tgt.y - src.y, tgt.x - src.x);
      const ax = tgt.x - Math.cos(angle) * 19;
      const ay = tgt.y - Math.sin(angle) * 19;
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(ax - 7 * Math.cos(angle - Math.PI / 6), ay - 7 * Math.sin(angle - Math.PI / 6));
      ctx.lineTo(ax - 7 * Math.cos(angle + Math.PI / 6), ay - 7 * Math.sin(angle + Math.PI / 6));
      ctx.closePath();
      ctx.fillStyle = dimmed ? "rgba(148,163,184,0.12)" : isFraudEdge ? "#EF4444" : "#3B82F6";
      ctx.fill();

      // Link label
      if (!dimmed) {
        const mx = (src.x + tgt.x) / 2;
        const my = (src.y + tgt.y) / 2;
        ctx.fillStyle = isFraudEdge ? "#f87171" : edgeLabelColor;
        ctx.font = `${isFraudEdge ? "bold " : ""}9.5px Inter`;
        ctx.textAlign = "center";
        ctx.fillText(link.label, mx, my - 5);
      }
      ctx.restore();
    });

    // Draw nodes
    nodes.forEach(node => {
      if (!node.x || !node.y) return;
      const isSelected = selectedNode?.id === node.id;
      const isFraudNode = node.color === "#EF4444" || (node.risk_flags && node.risk_flags.length > 0);
      const isSpotlit = spotlightIds.size === 0 || spotlightIds.has(node.id);

      ctx.save();
      if (!isSpotlit) ctx.globalAlpha = 0.25;

      // Danger / Selection Halo
      if (isSelected || isFraudNode) {
        ctx.beginPath();
        ctx.arc(node.x, node.y, isSelected ? 24 : 21, 0, 2 * Math.PI);
        ctx.fillStyle = isFraudNode ? "rgba(239,68,68,0.22)" : node.color + "33";
        ctx.fill();
        if (isFraudNode) {
          ctx.strokeStyle = "rgba(239,68,68,0.65)";
          ctx.lineWidth = 1.5;
          ctx.stroke();
        }
      }

      // Node circle
      ctx.beginPath();
      ctx.arc(node.x, node.y, 14, 0, 2 * Math.PI);
      ctx.fillStyle = node.color;
      ctx.fill();
      ctx.strokeStyle = isSelected ? (isDark ? "#ffffff" : "#0f172a") : node.color + "aa";
      ctx.lineWidth = isSelected ? 2.5 : 1.5;
      ctx.stroke();

      // Fraud warning tag above flagged nodes
      if (isFraudNode) {
        ctx.fillStyle = "#EF4444";
        ctx.font = "bold 9px Inter";
        ctx.textAlign = "center";
        const tag = node.risk_flags?.[0] ? `⚠ ${node.risk_flags[0].replace(/_/g, " ")}` : "⚠ FRAUD RISK";
        ctx.fillText(tag, node.x, node.y - 24);
      }

      // Node label
      ctx.fillStyle = labelTextColor;
      ctx.font = `${isSelected || isFraudNode ? "bold " : ""}11px Inter`;
      ctx.textAlign = "center";
      const lines = node.label.split("\n");
      lines.forEach((line, li) => {
        ctx.fillText(line, node.x!, node.y! + 27 + li * 13);
      });
      ctx.restore();
    });
  }, [nodes, links, selectedNode, spotlightIds]);

  const handleCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    
    // Scale client click coordinates to internal canvas 800x600 dimensions
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    const x = (e.clientX - rect.left) * scaleX;
    const y = (e.clientY - rect.top) * scaleY;

    for (const node of nodes) {
      if (!node.x || !node.y) continue;
      const dist = Math.hypot(x - node.x, y - node.y);
      if (dist < 16) {
        setSelectedNode(selectedNode?.id === node.id ? null : node);
        return;
      }
    }
    setSelectedNode(null);
  };

  return (
    <div>
      <div style={{ marginBottom: 32 }}>
        <h1 className="page-title">
          Relationship <span className="gradient-text">Intelligence</span>
        </h1>
        <p style={{ color: "var(--text-secondary)", marginTop: 6 }}>
          Entity graph — applicants, employers, assets, and guarantor relationships
        </p>
      </div>

      {/* Legend */}
      <div style={{ display: "flex", gap: 16, marginBottom: 20, flexWrap: "wrap" }}>
        {[
          { color: "#3B82F6", label: "Applicant" },
          { color: "#10B981", label: "Employer" },
          { color: "#F59E0B", label: "Asset (Collateral)" },
          { color: "#EF4444", label: "Conflict / Risk" },
        ].map(({ color, label }) => (
          <div key={label} style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ width: 12, height: 12, borderRadius: "50%", background: color }} />
            <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>{label}</span>
          </div>
        ))}
      </div>

      <div className="grid-3" style={{ gridTemplateColumns: "1fr 320px" }}>
        {/* Canvas */}
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          {loading ? (
            <div style={{ padding: 60, textAlign: "center" }}>
              <div className="spinner" style={{ margin: "0 auto 12px" }} />
              <div style={{ color: "var(--text-muted)" }}>Building relationship graph…</div>
            </div>
          ) : (
            <canvas
              ref={canvasRef}
              width={920}
              height={640}
              style={{ width: "100%", height: "auto", display: "block", cursor: "pointer" }}
              onClick={handleCanvasClick}
            />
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
                <div>Node ID: <span className="text-mono">{selectedNode.id}</span></div>
              </div>

              {/* Related links */}
              <div style={{ marginTop: 14 }}>
                <div style={{ fontWeight: 600, fontSize: 12, marginBottom: 8, color: "var(--text-secondary)" }}>
                  RELATIONSHIPS
                </div>
                {links.filter(l => l.source === selectedNode.id || l.target === selectedNode.id).map((l, i) => {
                  const otherId = l.source === selectedNode.id ? l.target : l.source;
                  const otherNode = nodes.find(n => n.id === otherId);
                  return (
                    <div key={i} style={{
                      fontSize: 12, padding: "6px 0",
                      borderBottom: "1px solid var(--border-subtle)",
                      color: l.is_risk ? "var(--reject)" : "var(--text-secondary)",
                    }}>
                      {l.source === selectedNode.id ? "→" : "←"} <span className="text-mono" style={{ fontWeight: 700 }}>{l.label}</span>{" "}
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
                Click any node to see its entity details and relationships.
                <br /><br />
                Red nodes indicate conflicts (double pledging, shell companies).
                Circular relationships may indicate coordinated fraud.
              </div>
            </div>
          )}

          <div className="card">
            <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 12 }}>Graph Stats</div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              {[
                { label: "Entities", value: nodes.length },
                { label: "Relationships", value: links.length },
                { label: "Applicants", value: nodes.filter(n => n.type === "applicant").length },
                { label: "Assets", value: nodes.filter(n => n.type === "asset").length },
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
            <div style={{
              padding: "14px 16px",
              borderBottom: "1px solid var(--border-subtle)",
              display: "flex", alignItems: "center", gap: 8,
            }}>
              <AlertTriangle size={15} color="var(--reject)" />
              <span style={{ fontWeight: 700, fontSize: 13 }}>Fraud Ring Detection</span>
              {!ringsLoading && fraudRings.length > 0 && (
                <span style={{
                  marginLeft: "auto", padding: "2px 8px", borderRadius: 20,
                  background: "rgba(239,68,68,0.15)", color: "var(--reject)",
                  fontSize: 11, fontWeight: 700,
                }}>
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
                              .filter(n =>
                                ring.cases.some(rc => n.label.toLowerCase().includes(rc.applicant_name.toLowerCase())) ||
                                n.label.toUpperCase().includes(ring.shared_entity.toUpperCase())
                              )
                              .map(n => n.id)
                          );
                          setSpotlightIds(linkedApplicants);
                        } else {
                          setSpotlightIds(new Set());
                        }
                      }}
                      style={{
                        borderRadius: 8, cursor: "pointer", overflow: "hidden",
                        border: `1px solid ${ring.severity === "HIGH" ? "rgba(239,68,68,0.3)" : "rgba(245,158,11,0.3)"}`,
                        background: ring.severity === "HIGH" ? "rgba(239,68,68,0.05)" : "rgba(245,158,11,0.05)",
                      }}
                    >
                      <div style={{ padding: "8px 10px", display: "flex", alignItems: "center", gap: 8 }}>
                        {ring.ring_type === "SHARED_EMPLOYER" ? <Users size={12} color={ring.severity === "HIGH" ? "var(--reject)" : "var(--hold)"} /> :
                          ring.ring_type === "LOAN_STACKING" ? <Link2 size={12} color="var(--reject)" /> :
                          <AlertTriangle size={12} color="var(--hold)" />}
                        <div style={{ flex: 1, minWidth: 0 }}>
                          <div style={{ fontSize: 12, fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                            {ring.ring_type_label}
                          </div>
                          <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
                            {ring.case_count} cases · {ring.shared_entity.slice(0, 22)}
                          </div>
                        </div>
                        <span style={{
                          fontSize: 10, fontWeight: 700, padding: "2px 6px", borderRadius: 10,
                          background: ring.severity === "HIGH" ? "rgba(239,68,68,0.2)" : "rgba(245,158,11,0.2)",
                          color: ring.severity === "HIGH" ? "var(--reject)" : "var(--hold)",
                        }}>{ring.severity}</span>
                      </div>
                      {expandedRing === ring.ring_id && (
                        <div style={{ padding: "0 10px 10px", borderTop: "1px solid var(--border-subtle)" }}>
                          <div style={{ fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.5, margin: "8px 0" }}>
                            {ring.description}
                          </div>
                          <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 600, marginBottom: 4 }}>LINKED CASES</div>
                          {ring.cases.slice(0, 3).map((c: any) => (
                            <div key={c.case_id} style={{ fontSize: 11, display: "flex", justifyContent: "space-between", padding: "3px 0" }}>
                              <span className="text-mono" style={{ color: "var(--text-primary)" }}>{c.case_id}</span>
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
