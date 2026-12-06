// Draft C1 types. Validation constraints are defined by project.schema.json.
export interface Node { id: number; x: number; y: number }
export interface Element {
  id: number; node_i: number; node_j: number; section_id: number | null;
  beta_deg: number; release_i: boolean; release_j: boolean;
}
export interface Support {
  id: number; node_id: number; x: "free" | "fixed"; y: "free" | "fixed";
  rotation: "free" | "fixed" | "spring"; rotation_stiffness: number | null;
}
export interface Material { id: number; name: string; elastic_modulus: number }
export interface Section {
  id: number; name: string; material_id: number;
  width: number; depth: number; area: number; ixx: number; iyy: number;
}
export interface LoadCase { id: number; name: string }
export interface MemberLoad {
  id: number; case_id: number; element_id: number;
  direction: "global_x" | "global_y" | "local_y"; value: number;
}
export interface NodalLoad {
  id: number; case_id: number; node_id: number; fx: number; fy: number; mz: number;
}
export interface Factor { case_id: number; factor: number }
export interface Combination { id: number; name: string; run: boolean; factors: Factor[] }
export interface Project {
  version: "0.1"; name: string; units: { length: "m" | "mm"; force: "kN" | "N" };
  nodes: Node[]; elements: Element[]; supports: Support[];
  materials: Material[]; sections: Section[]; load_cases: LoadCase[];
  member_loads: MemberLoad[]; nodal_loads: NodalLoad[]; combinations: Combination[];
}
