"""A 2025 Form 1040 worked out a second time, from the law and the form instructions.

It reads none of the rule content, so an error in one shows up as a difference between the two. An error both
make does not. ``tests/test_whole_return_live.py`` compares them. Whole dollars only, and only what ``Person``
can hold: no money was taken out of a retirement plan that lowers the saver's credit, and no state tax or other
deduction is set against investment income for the 3.8% tax.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction as F
import math

SINGLE, JOINT, SURVIVOR = "single", "married_filing_jointly", "qualifying_surviving_spouse"
SEPARATE, HEAD = "married_filing_separately", "head_of_household"
Amount = int | F  # ``min`` and ``max`` need both sides to be the same one

BRACKETS = {  # the top of the 10%, 12%, 22%, 24%, 32% and 35% brackets
    SINGLE: (11925, 48475, 103350, 197300, 250525, 626350),
    JOINT: (23850, 96950, 206700, 394600, 501050, 751600),
    SEPARATE: (11925, 48475, 103350, 197300, 250525, 375800),
    HEAD: (17000, 64850, 103350, 197300, 250500, 626350),
}
GAINS = {SINGLE: (48350, 533400), JOINT: (96700, 600050), SEPARATE: (48350, 300000), HEAD: (64750, 566700)}
STANDARD = {SINGLE: 15750, JOINT: 31500, SEPARATE: 15750, HEAD: 23625}
AMT_EXEMPTION = {SINGLE: (88100, 626350), HEAD: (88100, 626350), JOINT: (137000, 1252700), SEPARATE: (68500, 626350)}
BRACKETS[SURVIVOR], GAINS[SURVIVOR] = BRACKETS[JOINT], GAINS[JOINT]
STANDARD[SURVIVOR], AMT_EXEMPTION[SURVIVOR] = STANDARD[JOINT], AMT_EXEMPTION[JOINT]
MEDICARE = {SINGLE: 200000, HEAD: 200000, SURVIVOR: 200000, JOINT: 250000, SEPARATE: 125000}
INVESTMENT = {**MEDICARE, SURVIVOR: 250000}
EARNED_INCOME_CREDIT = (  # by children: rate, earnings at the largest credit, phaseout rate, and its start alone and jointly
    (F(765, 10000), 8490, F(765, 10000), 10620, 17730), (F(34, 100), 12730, F(1598, 10000), 23350, 30470),
    (F(40, 100), 17880, F(2106, 10000), 23350, 30470), (F(45, 100), 17880, F(2106, 10000), 23350, 30470))


@dataclass
class Person:
    """What a return is made from. ``ages``, ``blind``, ``ira`` and ``covered`` have one entry for each filer."""

    status: str
    ages: list[int]
    wages: list[int]
    blind: list[bool]
    children: list[int] = field(default_factory=list)
    interest: int = 0
    exempt_interest: int = 0
    private_activity: int = 0
    dividends: int = 0
    qualified: int = 0
    reit: int = 0
    gain_distributions: int = 0
    long_gain: int = 0
    short_gain: int = 0
    long_loss_carried: int = 0
    short_loss_carried: int = 0
    benefits: int = 0
    unemployment: int = 0
    ira_withdrawal: int = 0
    pension: int = 0
    educator: int = 0
    hsa: int = 0
    student_loan: int = 0
    ira: list[int] = field(default_factory=list)
    covered: list[bool] = field(default_factory=list)
    state_tax: int = 0
    gifts: int = 0
    medical: int = 0
    mortgage: int = 0
    tips: int = 0
    overtime: int = 0
    vehicle_interest: int = 0
    care: int = 0
    tuition: int = 0
    first_four_years: bool = True
    claimed: bool = False  # someone else can claim the filer, and does
    lived_apart: bool = False  # filing separately, and apart all year
    foreign_tax: int = 0
    winnings: int = 0
    gambling_losses: int = 0
    other_income: int = 0
    improvements: dict[str, int] = field(default_factory=dict)  # by kind, what each cost


def dollars(x: Amount) -> int:
    return math.floor(x + F(1, 2))


def percent(rate: Amount, x: Amount) -> int:
    return dollars(F(rate) * x / 100)


def over(x: Amount, limit: Amount) -> Amount:
    return x - limit if x > limit else 0


def thousandths(part: Amount, whole: int) -> F:
    """A decimal to three places, and no more than 1."""
    return min(F(dollars(F(part) * 1000 / whole), 1000), F(1))


def social_security_tax(wages: int) -> int:
    return min(dollars(F(62, 1000) * wages), 10918)


def medicare_tax(wages: int) -> int:
    """Box 6 of a Form W-2, with the extra 0.9% an employer withholds above $200,000."""
    return dollars(F(145, 10000) * wages) + dollars(F(9, 1000) * over(wages, 200000))


def tax(status: str, taxable: int) -> Amount:
    """The tax table below $100,000, and the rate schedule from there, which keeps cents."""
    x: Amount = taxable
    if taxable < 100000:
        if taxable < 5:
            return 0
        width = 10 if taxable < 25 else 25 if taxable < 3000 else 50
        low = taxable - (taxable - 5) % 10 if taxable < 25 else taxable - taxable % width
        x = F(2 * low + width, 2)
    total, low_end = F(0), 0
    for rate, top in zip((10, 12, 22, 24, 32, 35, 37), (*BRACKETS[status], 10 ** 12)):
        total += F(rate, 100) * over(min(x, top), low_end)
        low_end = top
    return dollars(total) if taxable < 100000 else total


def split_gains(status: str, ordinary: Amount, gains: Amount) -> tuple[Amount, Amount]:
    """How much of ``gains``, stacked on ``ordinary`` income, is taxed at 15% and at 20%."""
    zero, fifteen = GAINS[status]
    at_zero = min(gains, over(zero, ordinary))
    at_fifteen = min(gains - at_zero, over(fifteen, ordinary + at_zero))
    return at_fifteen, gains - at_zero - at_fifteen


def regular_tax(status: str, taxable: int, preferred: int) -> int:
    gains = min(preferred, taxable)
    fifteen, twenty = split_gains(status, taxable - gains, gains)
    # The instructions keep cents while adding, and round the total.
    split = tax(status, taxable - gains) + F(15, 100) * fifteen + F(20, 100) * twenty
    return min(dollars(split), dollars(tax(status, taxable)))


def taxable_benefits(status: str, benefits: int, other: int) -> int:
    """``other`` is all other income with tax-exempt interest. Someone who lived apart counts as single."""
    combined = other + F(benefits, 2)
    most = F(85, 100) * benefits
    if status == SEPARATE:
        return dollars(min(F(85, 100) * max(combined, F(0)), most))
    base, band = (32000, 12000) if status == JOINT else (25000, 9000)
    above = over(combined, base)
    half = min(F(min(above, band)) / 2, F(benefits, 2))
    return dollars(min(half + F(85, 100) * over(above, band), most))


def ira_deduction(p: Person, income: int) -> int:
    total = 0
    status = SINGLE if p.lived_apart else p.status
    for mine, paid in enumerate(p.ira):
        limit = 8000 if p.ages[mine] >= 50 else 7000
        if p.covered[mine]:
            start, width = {JOINT: (126000, 20000), SURVIVOR: (126000, 20000), SEPARATE: (0, 10000)}.get(status, (79000, 10000))
        elif any(p.covered):
            start, width = 236000, 10000
        else:
            start, width = 10 ** 12, 1
        if income >= start + width:
            limit = 0
        elif income > start:
            limit = max(math.ceil(F(limit * (start + width - income), width) / 10) * 10, 200)
        total += min(paid, limit)
    return total


def earned_income_credit(p: Person, earned: int, agi: int, investment: int) -> int:
    children = sum(age < 19 for age in p.children)
    # Someone filing separately can have it with a child, if they lived apart from their spouse.
    out_of_reach = p.claimed or p.status == SEPARATE and not (p.lived_apart and children)
    if out_of_reach or investment > 11950 or not (children or any(25 <= age < 65 for age in p.ages)):
        return 0
    rate, full, out, alone, jointly = EARNED_INCOME_CREDIT[min(children, 3)]
    start = jointly if p.status == JOINT else alone
    most = dollars(rate * full)

    def table(x: int) -> int:
        """A row of the IRS table: $50 wide, or up to where the credit ends. The row that reaches the most gives it."""
        low, end = x - x % 50, dollars(start + most / out)
        if x < 1 or x >= end:
            return 0
        middle = F(low + min(low + 50, end), 2)
        return most if low <= full < low + 50 or low < start < low + 50 else dollars(min(rate * middle, F(most)) - out * over(middle, start))
    return min(table(earned), table(agi)) if agi >= start else table(earned)


def home_improvements(costs: dict[str, int]) -> int:
    """Form 5695, Part II, before the limit for tax."""
    limits = {"insulation": 1200, "exterior-door": 250, "energy-audit": 150, "heat-pump-or-biomass": 2000}
    each = {kind: min(percent(30, cost), limits.get(kind, 600)) for kind, cost in costs.items() if kind != "solar-panels"}
    heat = each.pop("heat-pump-or-biomass", 0)
    return min(sum(each.values()), 1200) + heat


def minimum_tax(p: Person, income: int, taxable: int, preferred: int) -> int:
    """The tentative minimum tax on ``income`` (Form 6251, lines 4 to 9)."""
    if p.status == SEPARATE:
        income += min(percent(25, over(income, 900350)), 68500)
    exemption, start = AMT_EXEMPTION[p.status]
    base = int(over(income, over(exemption, percent(25, over(income, start)))))
    lower = 119550 if p.status == SEPARATE else 239100

    def rates(x: Amount) -> int:
        return percent(26, x) if x <= lower else percent(28, x) - lower // 50
    gains = min(preferred, base)
    fifteen, twenty = split_gains(p.status, over(taxable, preferred), gains)
    return min(rates(base - gains) + percent(15, fifteen) + percent(20, twenty), rates(base))


def work_out(p: Person) -> dict[str, int]:
    """Each line's amount, by the id of the line."""
    joint, separate = p.status == JOINT, p.status == SEPARATE
    alone = p.status in (SINGLE, HEAD)
    wages = sum(p.wages)
    threshold = MEDICARE[p.status]

    # Income
    short = p.short_gain - p.short_loss_carried
    long = p.long_gain + p.gain_distributions - p.long_loss_carried
    gain = max(short + long, -1500 if separate else -3000)
    preferred = p.qualified + max(min(long, short + long), 0)
    income = wages + p.interest + p.dividends + gain + p.unemployment + p.ira_withdrawal + p.pension - p.educator - p.hsa
    income += p.winnings + p.other_income
    benefit_status = SINGLE if p.lived_apart else p.status
    ira = ira_deduction(p, income + taxable_benefits(benefit_status, p.benefits, income + p.exempt_interest))
    benefits = taxable_benefits(benefit_status, p.benefits, income + p.exempt_interest - ira)
    before_loan = income + benefits - ira
    start, width = (170000, 30000) if joint else (85000, 15000)
    paid_interest = 0 if separate or p.claimed else min(p.student_loan, 2500)
    loan = paid_interest - dollars(paid_interest * thousandths(over(before_loan, start), width))
    agi = before_loan - loan

    # Deductions
    extra = sum(age >= 65 for age in p.ages) + sum(p.blind)
    standard = STANDARD[p.status]
    if p.claimed:
        standard = min(standard, max(1350, wages + 450))
    standard += extra * (2000 if alone else 1600)
    share = 2 if separate else 1
    cap = F(max(40000 - percent(30, over(agi, 500000 // share)), 10000), share)  # halved after it is phased down
    state_tax = dollars(min(F(p.state_tax), cap))
    itemized = (state_tax + p.mortgage + min(p.gifts, percent(60, max(agi, 0)))
                + min(p.gambling_losses, p.winnings) + int(over(p.medical, percent(F(15, 2), max(agi, 0)))))
    deduction = max(standard, itemized)
    vehicle = max(min(p.vehicle_interest, 10000) - 200 * math.ceil(F(over(agi, 200000 if joint else 100000)) / 1000), 0)
    tips = overtime = senior = 0
    if not separate:
        cut = 100 * int(over(agi, 300000 if joint else 150000) // 1000)
        tips = max(min(p.tips, 25000) - cut, 0)
        overtime = max(min(p.overtime, 25000 if joint else 12500) - cut, 0)
        each = max(6000 - percent(6, over(agi, 150000 if joint else 75000)), 0)
        senior = each * sum(age >= 65 for age in p.ages)
    more = tips + overtime + vehicle + senior
    before_reit = max(agi - deduction - more, 0)
    reit = min(percent(20, p.reit), percent(20, over(before_reit, preferred)))
    taxable = before_reit - reit

    # Tax
    regular = regular_tax(p.status, taxable, preferred)
    added_back = state_tax if itemized > standard else standard
    minimum = minimum_tax(p, agi - deduction - more - reit + senior + added_back + p.private_activity, taxable, preferred)
    alternative = max(minimum - regular, 0)
    left = regular + alternative
    foreign = min(p.foreign_tax, regular)
    left -= foreign

    # Credits, each limited to the tax the ones before it leave
    young = sum(age < 13 for age in p.children)
    care = 0
    if p.care and young and not separate:
        rate = 35 - min(15, math.ceil(F(over(agi, 15000)) / 2000))
        care = min(left, percent(rate, min(p.care, 3000 * min(young, 2), *p.wages)))
    left -= care
    college = refunded = 0
    if p.tuition and not separate and not p.claimed:
        top, width = (180000, 20000) if joint else (90000, 10000)
        part = min(F(over(top, agi)) / width, F(1))  # Form 8863 takes three places or more
        if p.first_four_years:
            full = dollars((min(p.tuition, 2000) + percent(25, over(min(p.tuition, 4000), 2000))) * part)
            refunded = percent(40, full)
            college = min(left, full - refunded)
        else:
            college = min(left, dollars(percent(20, min(p.tuition, 10000)) * part))
    left -= college
    times = F(2) if joint else F(3, 2) if p.status == HEAD else F(1)
    rate = next((rate for limit, rate in ((23750, 50), (25500, 20), (39500, 10)) if agi <= limit * times), 0)
    savers = 0 if p.claimed else min(left, percent(rate, sum(min(paid, 2000) for paid in p.ira)))
    left -= savers
    home = min(left, home_improvements(p.improvements))
    left -= home
    under_17 = sum(age < 17 for age in p.children)
    for_children = 2200 * under_17 + 500 * (len(p.children) - under_17)
    for_children = max(for_children - 50 * math.ceil(F(over(agi, 400000 if joint else 200000)) / 1000), 0)
    used = min(for_children, left)
    left -= used
    solar = min(left, percent(30, p.improvements.get("solar-panels", 0)))
    left -= solar
    earned_credit = earned_income_credit(p, wages, agi, p.interest + p.exempt_interest + p.dividends + max(short + long, 0))
    unused = min(for_children - used, 1700 * under_17)
    refundable = percent(15, over(wages, 2500))
    if under_17 >= 3:
        payroll = sum(social_security_tax(w) + medicare_tax(w) for w in p.wages)
        refundable = max(refundable, payroll - earned_credit)

    # Other taxes
    medicare = dollars(F(9, 1000) * over(wages, threshold))
    withheld = max(sum(medicare_tax(w) for w in p.wages) - percent(F(145, 100), wages), 0)
    if max(p.wages) <= 200000:
        withheld = 0  # no employer held back the extra 0.9%, so what is left comes from rounding box 6
    investment = dollars(F(38, 1000) * min(max(p.interest + p.dividends + gain, 0), over(agi, INVESTMENT[p.status])))
    early = percent(10, p.ira_withdrawal) if p.ages[0] < 59 else 0
    return {
        "form1040.line-6b": benefits, "form1040.line-7a": gain, "form1040.line-11a": agi, "form1040.line-12e": deduction,
        "form1040.line-13a": reit, "form1040.line-13b": more, "form1040.line-15": taxable, "form1040.line-16": regular,
        "form1040.line-19": used, "form1040.line-24": left + medicare + investment + early,
        "form1040.line-25c": withheld, "form1040.line-27a": earned_credit, "form1040.line-28": min(unused, refundable), "form1040.line-29": refunded,
        "schedule1.line-20": ira, "schedule1.line-21": loan,
        "schedule2.line-2": alternative, "schedule2.line-8": early, "schedule2.line-11": medicare,
        "schedule2.line-12": investment,
        "schedule3.line-1": foreign, "schedule3.line-5a": solar, "schedule3.line-5b": home,
        "schedule3.line-2": care, "schedule3.line-3": college, "schedule3.line-4": savers,
    }
