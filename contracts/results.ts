export interface Forces { axial: number; shear: number; moment: number }
export interface Station extends Forces { x: number; deflection: number; extension: number }
export interface ExtremeValue { value: number; x: number }
export interface Extreme { min: ExtremeValue; max: ExtremeValue }
export interface Member {
  element_id: number; length: number; end_i: Forces; end_j: Forces;
  stations: Station[];
  extrema: Record<"axial" | "shear" | "moment" | "deflection" | "extension", Extreme>;
}
export interface Reaction { node_id: number; fx: number; fy: number; mz: number }
export interface Displacement { node_id: number; ux: number; uy: number; rotation: number }
export interface CombinationResult {
  combination_id: number; reactions: Reaction[]; displacements: Displacement[]; members: Member[];
}
export interface LoadCaseResult {
  case_id: number; reactions: Reaction[]; displacements: Displacement[]; members: Member[];
}
export interface Results {
  version: "0.1"; project_sha256: string; engine: string; combinations: CombinationResult[]; load_cases?: LoadCaseResult[];
}
