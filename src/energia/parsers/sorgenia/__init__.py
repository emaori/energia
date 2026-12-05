"""Built-in parsers for verified Sorgenia formats with detailed billing rows."""

from energia.parsers.sorgenia.electricity import SorgeniaElectricityParser


def sorgenia_parsers():
    return (SorgeniaElectricityParser(),)


__all__ = ["SorgeniaElectricityParser", "sorgenia_parsers"]
