import type { Project } from "./project";

export type Collection = Exclude<keyof Project, "version" | "name" | "units">;
type Entity<K extends Collection> = Project[K][number];
export type AddCommand = {
  [K in Collection]: { type: "add"; collection: K; item: Entity<K> }
}[Collection];
export type ReplaceCommand = {
  [K in Collection]: { type: "replace"; collection: K; id: number; item: Entity<K> }
}[Collection];
export type DeleteCommand = { type: "delete"; collection: Collection; id: number };
export type MoveNodesCommand = { type: "move_nodes"; ids: number[]; dx: number; dy: number };
export type ReplicateCommand = {
  type: "replicate"; ids: number[]; dx: number; dy: number; copies: number;
  include_elements: boolean; copy_supports: boolean; copy_loads: boolean;
};
export type SetNameCommand = { type: "set_name"; name: string };
export type RenumberNodesCommand = { type: "renumber_nodes" };
export type RenumberElementsCommand = { type: "renumber_elements" };
export type SplitElementCommand = { type: "split_element"; id: number; fraction: number };
export type MergeNodesCommand = { type: "merge_nodes"; target_id: number; source_id: number };
export type SetUnitsCommand = {
  type: "set_units"; units: { length: "m" | "mm"; force: "kN" | "N" };
};
export type SingleCommand = AddCommand | ReplaceCommand | DeleteCommand |
  MoveNodesCommand | ReplicateCommand | SetNameCommand | RenumberNodesCommand |
  RenumberElementsCommand | SplitElementCommand | MergeNodesCommand | SetUnitsCommand;
export type Command = SingleCommand | { type: "batch"; commands: SingleCommand[] };
