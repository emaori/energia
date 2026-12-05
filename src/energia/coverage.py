"""Coverage and annual comparisons without filling gaps or prorating invoices."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable

from energia.model import Invoice


@dataclass(frozen=True, kw_only=True)
class Coverage:
    start: date
    end: date
    covered_days: int
    missing_ranges: tuple[tuple[date,date], ...]
    estimated_days: int

    @property
    def complete(self):
        return not self.missing_ranges and self.estimated_days == 0


@dataclass(frozen=True, kw_only=True)
class AnnualSummary:
    year: int
    service_total_cents: int
    payable_total_cents: int
    coverage: Coverage
    excluded_invoice_ids: tuple[str, ...]
    calendar_days: frozenset[tuple[int,int]]


def _days(invoices, start, end):
    documented, estimated = set(), set()
    for invoice in invoices:
        if invoice.status != 'active':
            continue
        for period in invoice.periods:
            a,b = max(start,period.starts_on).toordinal(),min(end,period.ends_on).toordinal()
            target = documented if period.allocation=='document' and period.source.method!='reconstructed' else estimated
            target.update(range(a,b+1))
    return documented, estimated-documented


def coverage(invoices: Iterable[Invoice], start: date, end: date) -> Coverage:
    if start>end:
        raise ValueError('Coverage start exceeds end')
    days, estimates = _days(invoices,start,end)
    missing = sorted(set(range(start.toordinal(),end.toordinal()+1))-days)
    ranges = []
    for value in missing:
        if ranges and value==ranges[-1][1]+1:
            ranges[-1]=(ranges[-1][0],value)
        else:
            ranges.append((value,value))
    return Coverage(start=start,end=end,covered_days=len(days),estimated_days=len(estimates),
                    missing_ranges=tuple((date.fromordinal(a),date.fromordinal(b)) for a,b in ranges))


def annual_summary(invoices: Iterable[Invoice], year: int) -> AnnualSummary:
    rows = tuple(r for r in invoices if r.status=='active')
    if len({r.supply_id for r in rows}) > 1:
        raise ValueError('Annual coverage must be calculated separately for each supply')
    if len({r.currency for r in rows}) > 1:
        raise ValueError('Annual totals require a single currency')
    start,end=date(year,1,1),date(year,12,31)
    included,excluded=[],[]
    for row in rows:
        if any(p.starts_on<=end and p.ends_on>=start for p in row.periods):
            if all(p.starts_on>=start and p.ends_on<=end for p in row.periods):
                included.append(row)
            else:
                excluded.append(row.id)
    # A cross-year invoice has no documented annual monetary allocation.
    covered,_ = _days(included,start,end)
    return AnnualSummary(year=year,service_total_cents=sum(r.service_total_cents for r in included),
                         payable_total_cents=sum(r.payable_total_cents for r in included),
                         coverage=coverage(included,start,end),excluded_invoice_ids=tuple(excluded),
                         calendar_days=frozenset((date.fromordinal(n).month,date.fromordinal(n).day) for n in covered))


def annual_change(first: AnnualSummary, second: AnnualSummary) -> Decimal | None:
    """Change from first to second, only on equally covered calendar periods."""
    if (first.excluded_invoice_ids or second.excluded_invoice_ids or first.coverage.estimated_days
            or second.coverage.estimated_days or not first.calendar_days or not first.service_total_cents):
        return None
    if not (first.coverage.complete and second.coverage.complete) and first.calendar_days!=second.calendar_days:
        return None
    return (Decimal(second.service_total_cents)/Decimal(first.service_total_cents)-1)*100
