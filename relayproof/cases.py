"""Synthetic tickets and executable release candidates. Labels live in tests/."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Issue:
    service: str
    message: str
    broken: str
    family: str = "current"


@dataclass(frozen=True)
class Build:
    service: str
    version: str
    mode: str

    @property
    def key(self):
        return f"{self.service}-{self.version}"


ISSUES = [
    Issue("Atlas", "A quoted display name containing a comma turned into two fields.", "split"),
    Issue("Finch", "We lost the blank last field in every row. The empty column matters.", "compact"),
    Issue("Cove", "A double quote inside a product name disappears from the imported text.", "unquote"),
    Issue("Vale", "A note with a newline inside one cell creates an extra record.", "lines"),
    Issue("Kite", "An empty column vanished on an older edition of this importer.", "compact", "retired"),
]

BUILDS = [
    Build("Atlas", "107", "split"),
    Build("Atlas", "108", "standard"),
    Build("Finch", "244", "standard"),
    Build("Cove", "151", "unquote"),
    Build("Vale", "392", "lines"),
    Build("Atlas", "109", "truncate"),
    Build("Cove", "152", "standard"),
    Build("Vale", "393", "standard"),
    Build("Finch", "245", "compact"),
    Build("Kite", "210", "standard"),
    Build("Finch", "246", "truncate"),
    Build("Cove", "153", "split"),
    Build("Vale", "394", "truncate"),
    Build("Atlas", "110", "compact"),
]

# Each sample has a single edge case surrounded by ordinary customer rows.
EXAMPLES = {
    "comma": ["Ari", "Lake, Mia", "blue"],
    "empty": ["Ari", "Lake", ""],
    "quote": ["Ari", '8" frame', "blue"],
    "newline": ["Ari", "north\nsouth", "blue"],
}

SMOKE = [["Ada", "London", "blue"]]
