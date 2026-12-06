"""Draft project contract types; numbers use the units in README."""

from typing import Literal, TypedDict


class Units(TypedDict):
    length: Literal["m", "mm"]
    force: Literal["kN", "N"]


class Node(TypedDict):
    id: int
    x: float
    y: float


class Element(TypedDict):
    id: int
    node_i: int
    node_j: int
    section_id: int | None
    beta_deg: float
    release_i: bool
    release_j: bool


class Support(TypedDict):
    id: int
    node_id: int
    x: Literal["free", "fixed"]
    y: Literal["free", "fixed"]
    rotation: Literal["free", "fixed", "spring"]
    rotation_stiffness: float | None


class Material(TypedDict):
    id: int
    name: str
    elastic_modulus: float


class Section(TypedDict):
    id: int
    name: str
    material_id: int
    width: float
    depth: float
    area: float
    ixx: float
    iyy: float


class LoadCase(TypedDict):
    id: int
    name: str


class MemberLoad(TypedDict):
    id: int
    case_id: int
    element_id: int
    direction: Literal["global_x", "global_y", "local_y"]
    value: float


class NodalLoad(TypedDict):
    id: int
    case_id: int
    node_id: int
    fx: float
    fy: float
    mz: float


class Factor(TypedDict):
    case_id: int
    factor: float


class Combination(TypedDict):
    id: int
    name: str
    run: bool
    factors: list[Factor]


class Project(TypedDict):
    version: Literal["0.1"]
    name: str
    units: Units
    nodes: list[Node]
    elements: list[Element]
    supports: list[Support]
    materials: list[Material]
    sections: list[Section]
    load_cases: list[LoadCase]
    member_loads: list[MemberLoad]
    nodal_loads: list[NodalLoad]
    combinations: list[Combination]


class Forces(TypedDict):
    axial: float
    shear: float
    moment: float


class Station(Forces):
    x: float
    deflection: float
    extension: float


class ExtremeValue(TypedDict):
    value: float
    x: float


class Extreme(TypedDict):
    min: ExtremeValue
    max: ExtremeValue


class Extrema(TypedDict):
    axial: Extreme
    shear: Extreme
    moment: Extreme
    deflection: Extreme
    extension: Extreme


class Member(TypedDict):
    element_id: int
    length: float
    end_i: Forces
    end_j: Forces
    stations: list[Station]
    extrema: Extrema


class Reaction(TypedDict):
    node_id: int
    fx: float
    fy: float
    mz: float


class Displacement(TypedDict):
    node_id: int
    ux: float
    uy: float
    rotation: float


class CombinationResult(TypedDict):
    combination_id: int
    reactions: list[Reaction]
    displacements: list[Displacement]
    members: list[Member]


class LoadCaseResult(TypedDict):
    case_id: int
    reactions: list[Reaction]
    displacements: list[Displacement]
    members: list[Member]


class _RequiredResults(TypedDict):
    version: Literal["0.1"]
    project_sha256: str
    engine: str
    combinations: list[CombinationResult]


class Results(_RequiredResults, total=False):
    load_cases: list[LoadCaseResult]


Collection = Literal["nodes", "elements", "supports", "materials", "sections",
                     "load_cases", "member_loads", "nodal_loads", "combinations"]
Entity = Node | Element | Support | Material | Section | LoadCase | MemberLoad | NodalLoad | Combination


class AddCommand(TypedDict):
    type: Literal["add"]
    collection: Collection
    item: Entity


class ReplaceCommand(TypedDict):
    type: Literal["replace"]
    collection: Collection
    id: int
    item: Entity


class DeleteCommand(TypedDict):
    type: Literal["delete"]
    collection: Collection
    id: int


class MoveNodesCommand(TypedDict):
    type: Literal["move_nodes"]
    ids: list[int]
    dx: float
    dy: float


class ReplicateCommand(TypedDict):
    type: Literal["replicate"]
    ids: list[int]
    dx: float
    dy: float
    copies: int
    include_elements: bool
    copy_supports: bool
    copy_loads: bool


class SetNameCommand(TypedDict):
    type: Literal["set_name"]
    name: str


class RenumberNodesCommand(TypedDict):
    type: Literal["renumber_nodes"]


class RenumberElementsCommand(TypedDict):
    type: Literal["renumber_elements"]


class SplitElementCommand(TypedDict):
    type: Literal["split_element"]
    id: int
    fraction: float


class MergeNodesCommand(TypedDict):
    type: Literal["merge_nodes"]
    target_id: int
    source_id: int


class SetUnitsCommand(TypedDict):
    type: Literal["set_units"]
    units: Units


SingleCommand = (AddCommand | ReplaceCommand | DeleteCommand | MoveNodesCommand |
                 ReplicateCommand | SetNameCommand | RenumberNodesCommand |
                 RenumberElementsCommand | SplitElementCommand | MergeNodesCommand | SetUnitsCommand)


class BatchCommand(TypedDict):
    type: Literal["batch"]
    commands: list[SingleCommand]


Command = SingleCommand | BatchCommand
