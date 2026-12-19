"""Built-in parsers for Acinque bills with Scontrino, Box offerta and readings."""

from energia.parsers.acinque.electricity import AcinqueElectricityParser
from energia.parsers.acinque.gas import AcinqueGasParser


def acinque_parsers():
    return (AcinqueElectricityParser(), AcinqueGasParser())


__all__ = ["AcinqueElectricityParser", "AcinqueGasParser", "acinque_parsers"]
