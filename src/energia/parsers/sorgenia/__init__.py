"""Built-in parsers for verified Sorgenia formats with detailed billing rows."""

from energia.parsers.sorgenia.gas import SorgeniaGasParser
from energia.parsers.sorgenia.electricity import SorgeniaElectricityParser


def sorgenia_parsers():
    return (SorgeniaElectricityParser(), SorgeniaGasParser())


__all__ = ["SorgeniaElectricityParser", "SorgeniaGasParser", "sorgenia_parsers"]
