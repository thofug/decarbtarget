"""decarbtarget: derive, time and benchmark corporate emission reduction targets.

Modules
-------
methods    Module 1: SBTi method selection (CNZS V1.3.1 and V2.0 as switchable rulebooks)
timing     Module 2: base year / target year / boundary choice against a forecast
budgets    Module 3: carbon budget allocation beyond SBTi (effort-sharing principles)
alignment  Module 4: temperature alignment of a planning round
"""

from .inputs import Company, Event, load_company

__all__ = ["Company", "Event", "load_company"]
__version__ = "0.1.0"
