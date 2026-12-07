"""Pokémon Champions AI Battle Intelligence (PCBI).

Single-battle analysis toolkit for Pokémon Champions:
data management, stat / damage engines, metagame analysis, team building,
team-preview selection, in-battle decision support, screenshot reading and
battle history analysis.

Design rule: every number shown to the user is produced by deterministic code
in this package. Natural-language explanations are generated *from* those
numbers (see ``pcbi.explain``) and never feed back into the calculations.
"""

__version__ = "0.1.0"
