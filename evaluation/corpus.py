"""The documents searched by the evaluation: 10 fictional clients, 32 documents.

Separate from the README's sample data (seed.py), so the examples there stay stable
and this set can grow. Documents use the wording real ones do, not the wording of
the queries: a lease rather than a "tenancy agreement", a grant of probate rather
than an "inheritance". Every person, company and number is made up.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class EvalDocument:
    key: str
    title: str
    content: str


@dataclass(frozen=True)
class EvalClient:
    first_name: str
    last_name: str
    email: str
    description: str
    documents: tuple[EvalDocument, ...]


def _doc(key: str, title: str, content: str) -> EvalDocument:
    return EvalDocument(key, title, content)


CORPUS = (
    EvalClient(
        "Oliver",
        "Grant",
        "oliver.grant@grantcapital.example.co.uk",
        "Founder of a London logistics firm; sold it in 2025.",
        (
            _doc(
                "grant_gas_bill",
                "British Gas bill January 2026",
                "Gas bill for 14 Chelsea Park Gardens, London SW3, for 1 December 2025 to "
                "31 January 2026. Account holder: Oliver Grant. Amount due: GBP 312.55.",
            ),
            _doc(
                "grant_passport",
                "Passport: Oliver Grant",
                "Certified copy of the British passport of Oliver Grant, issued 2022, "
                "expiring 2032. Certified by a solicitor on 3 February 2026.",
            ),
            _doc(
                "grant_sale",
                "Completion statement: Grant Logistics Ltd",
                "Completion statement for the sale of the entire share capital of Grant "
                "Logistics Ltd to a private equity buyer on 30 June 2025. Net proceeds to "
                "Oliver Grant after fees and tax: GBP 42 million.",
            ),
            _doc(
                "grant_tax_return",
                "Self assessment tax return 2024/25",
                "SA100 return filed with HMRC for the 2024/25 tax year. Total income "
                "GBP 1.2 million, mostly dividends from Grant Logistics Ltd. Income tax "
                "due: GBP 470,000.",
            ),
        ),
    ),
    EvalClient(
        "Mei Lin",
        "Tan",
        "meilin.tan@example.sg",
        "Singapore-based investor in technology start-ups.",
        (
            _doc(
                "tan_utility",
                "SP Group statement February 2026",
                "Monthly electricity and water charges for 8 Nassim Road, Singapore 258372. "
                "Customer: Tan Mei Lin. Total payable: SGD 486.10.",
            ),
            _doc(
                "tan_identity_card",
                "NRIC copy",
                "Copy of the Singapore National Registration Identity Card of Tan Mei Lin.",
            ),
            _doc(
                "tan_tax_residence",
                "Certificate of residence for tax purposes",
                "The Inland Revenue Authority of Singapore certifies that Tan Mei Lin is "
                "resident in Singapore for tax purposes for the year 2026.",
            ),
            _doc(
                "tan_risk_profile",
                "Risk profile questionnaire",
                "Completed questionnaire on investment experience and risk tolerance. "
                "Result: balanced. Horizon of five to seven years; accepts a fall in value "
                "of up to 15% in a bad year.",
            ),
        ),
    ),
    EvalClient(
        "Henrik",
        "Larsen",
        "henrik@larsen-shipping.example.dk",
        "Second-generation owner of a Danish shipping company.",
        (
            _doc(
                "larsen_bank_statement",
                "Danske Bank statement March 2026",
                "Bank statement for the current account of Henrik Larsen, posted to "
                "Strandvejen 101, 2900 Hellerup. Closing balance: DKK 4,812,000.",
            ),
            _doc(
                "larsen_probate",
                "Grant of probate: estate of Erik Larsen",
                "Probate court decision naming Henrik Larsen sole heir to the estate of his "
                "father, Erik Larsen, including 60% of Larsen Shipping A/S and a house in "
                "Skagen.",
            ),
            _doc(
                "larsen_share_register",
                "Register of shareholders: Larsen Shipping A/S",
                "Extract from the register of shareholders of Larsen Shipping A/S as of "
                "1 January 2026: Henrik Larsen 60%, Larsen Family Foundation 40%.",
            ),
        ),
    ),
    EvalClient(
        "Isabel",
        "Romero",
        "isabel.romero@example.es",
        "Cardiologist in Madrid with a holiday home in Marbella.",
        (
            _doc(
                "romero_lease",
                "Rental contract Calle de Serrano",
                "Lease for a flat at Calle de Serrano 45, 28001 Madrid, from 1 February "
                "2026, for three years. Tenant: Isabel Romero. Monthly rent: EUR 2,900.",
            ),
            _doc(
                "romero_payslips",
                "Payslips October to December 2025",
                "Monthly salary from Hospital Universitario La Paz, gross EUR 9,400, for "
                "Isabel Romero, cardiologist.",
            ),
            _doc(
                "romero_valuation",
                "Valuation of holiday home in Marbella",
                "Surveyor's appraisal of the villa at Urbanización Sierra Blanca, Marbella. "
                "Market value: EUR 1.9 million.",
            ),
        ),
    ),
    EvalClient(
        "Thomas",
        "Becker",
        "t.becker@example.de",
        "Retired engineer in Munich.",
        (
            _doc(
                "becker_registration",
                "Meldebescheinigung",
                "Registration certificate from the City of Munich confirming that Thomas "
                "Becker has lived at Leopoldstraße 77, 80802 München since 2009.",
            ),
            _doc(
                "becker_id_card",
                "Personalausweis",
                "Copy of the German national ID card of Thomas Becker, valid until 2030.",
            ),
            _doc(
                "becker_tax_assessment",
                "Einkommensteuerbescheid 2024",
                "Income tax assessment from the Munich tax office for 2024. Taxable income "
                "EUR 186,000, mainly from a company pension and rental property.",
            ),
            _doc(
                "becker_suitability",
                "Suitability report 2026",
                "Recommendation to move 40% of the portfolio into global government bonds, "
                "given the client's age and need for steady income.",
            ),
        ),
    ),
    EvalClient(
        "Amara",
        "Okafor",
        "amara.okafor@example.com",
        "Commercial lawyer in London; holds her investments through a company.",
        (
            _doc(
                "okafor_council_tax",
                "Council tax bill 2026/27",
                "London Borough of Camden council tax bill for 22 Albert Street, NW1, for "
                "the year from April 2026. Annual amount: GBP 2,950.",
            ),
            _doc(
                "okafor_passport",
                "Nigerian passport, certified copy",
                "Certified copy of the Nigerian passport of Amara Okafor, valid until 2029.",
            ),
            _doc(
                "okafor_beneficial_owner",
                "Beneficial ownership declaration",
                "Declaration that Amara Okafor is the ultimate beneficial owner of Okafor "
                "Holdings Ltd, holding 100% of the shares and votes.",
            ),
        ),
    ),
    EvalClient(
        "Claire",
        "Dubois",
        "claire.dubois@example.fr",
        "Gallery owner in Paris.",
        (
            _doc(
                "dubois_driving_licence",
                "Permis de conduire",
                "Copy of the French driving licence of Claire Dubois, issued in 2015.",
            ),
            _doc(
                "dubois_power_of_attorney",
                "Power of attorney",
                "Notarised power of attorney giving Pierre Dubois authority to operate "
                "the accounts of Claire Dubois while she lives abroad.",
            ),
            _doc(
                "dubois_marriage",
                "Marriage certificate",
                "Extract of the marriage record of Claire Dubois and Pierre Dubois, "
                "registered in Paris 4e in 2012.",
            ),
        ),
    ),
    EvalClient(
        "James",
        "Whitfield",
        "james.whitfield@example.co.uk",
        "Beneficiary of a Jersey family trust; retired barrister.",
        (
            _doc(
                "whitfield_trust_deed",
                "Whitfield Family Trust deed",
                "Deed of settlement establishing the Whitfield Family Trust under Jersey "
                "law. Trustee: Saint Helier Trust Company. Beneficiaries: James Whitfield "
                "and his children.",
            ),
            _doc(
                "whitfield_letter_of_wishes",
                "Letter of wishes",
                "Letter from the settlor to the trustees of the Whitfield Family Trust, "
                "asking that income be used for the grandchildren's education.",
            ),
            _doc(
                "whitfield_pension",
                "SIPP annual statement 2025",
                "Annual statement for the self-invested personal pension of James "
                "Whitfield. Value on 5 April 2026: GBP 2.3 million.",
            ),
        ),
    ),
    EvalClient(
        "Yuki",
        "Sato",
        "yuki.sato@example.jp",
        "Majority shareholder of a family holding company in Osaka.",
        (
            _doc(
                "sato_dividends",
                "Dividend statement 2025",
                "Dividends paid to Yuki Sato by Sato Holdings KK during 2025: JPY 180 "
                "million, before withholding tax.",
            ),
            _doc(
                "sato_review_notes",
                "Annual review meeting notes",
                "Met Yuki Sato in Osaka. Discussed a gift to his daughter for her first "
                "flat, the planned move to Kyoto, and keeping the bond ladder as it is.",
            ),
        ),
    ),
    EvalClient(
        "Fatima",
        "Al-Sayed",
        "fatima.alsayed@example.ae",
        "Property investor in Dubai.",
        (
            _doc(
                "alsayed_villa_sale",
                "Sale of villa, Dubai Hills",
                "Title transfer confirming the sale of a villa in Dubai Hills Estate by "
                "Fatima Al-Sayed for AED 14.5 million on 12 March 2026.",
            ),
            _doc(
                "alsayed_mortgage",
                "Mortgage offer",
                "Mortgage offer from Emirates NBD for AED 6 million over 20 years, secured "
                "on an apartment in Dubai Marina.",
            ),
            _doc(
                "alsayed_gym",
                "Gym membership receipt",
                "Annual membership at a fitness club in Jumeirah, paid by card. AED 9,000.",
            ),
        ),
    ),
)
