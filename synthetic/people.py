"""Made-up people, addresses and ID numbers.

Each number follows a rule from docs/test-data.md that stops it from belonging to anyone.
"""

import random
import string
from dataclasses import dataclass
from typing import Literal

from stdnum import verhoeff

State = Literal["Tamil Nadu", "Karnataka"]

# (M or F, name, relation, relative's name). Made-up combinations of common names.
# Before adding one, search the web for it and drop it if it points to a public figure.
# Leave out names hidden inside everyday words, such as Mary in "summary". Later tests look for
# leaked names in text with its spaces removed, and those would raise false alarms.
NAMES = [
    # Tamil
    ("M", "Murugan Selvaraj", "S/o", "Chinnasamy"),
    ("M", "P. S. Venkatachalam", "S/o", "P. Sundaram"),
    ("M", "Vetrivel", "S/o", "Arumugam"),
    ("F", "Thenmozhi Ilango", "W/o", "Ilango Perumal"),
    ("F", "R. Kalaiselvi", "D/o", "Rathinavel"),
    ("F", "Poongodi", "W/o", "Palanivel"),
    ("M", "S. Manimaran", "S/o", "Shanmugasundaram"),
    ("F", "Kayalvizhi Ezhilarasan", "D/o", "Ezhilarasan"),
    # Kannada
    ("M", "Basavaraj Hiremath", "S/o", "Shivappa Hiremath"),
    ("M", "H. N. Manjunatha", "S/o", "Nanjundaiah"),
    ("M", "Ningegowda", "S/o", "Siddegowda"),
    ("M", "Veerabhadra Angadi", "S/o", "Fakirappa Angadi"),
    ("F", "K. R. Savithramma", "W/o", "Ramegowda"),
    ("M", "Lakshmikanth Gowda", "S/o", "Thimmegowda"),
    ("F", "Nagarathna Shetty", "D/o", "Sudhakar Shetty"),
    ("F", "Gangamma", "W/o", "Huchappa"),
    # Marathi
    ("F", "Sanjivani Bhosale", "W/o", "Tukaram Bhosale"),
    ("M", "Machhindra Kamthe", "S/o", "Baburao Kamthe"),
    ("F", "Ashwini Gokhale", "D/o", "Madhukar Gokhale"),
    ("M", "V. B. Sawant", "S/o", "Bhaskar Sawant"),
    ("M", "Nilesh Waghmare", "S/o", "Eknath Waghmare"),
    # Telugu
    ("M", "Narasimhulu Chintala", "S/o", "Yellaiah Chintala"),
    ("F", "Padmavathi Yerramilli", "W/o", "Satyanarayana Yerramilli"),
    ("M", "G. Koteswara Rao", "S/o", "G. Subbarayudu"),
    ("F", "Swarnalatha Medikonda", "D/o", "Raghavulu Medikonda"),
    ("M", "Veeraiah", "S/o", "Mallaiah"),
    # Hindi
    ("M", "Rajesh Kumar Tripathi", "S/o", "Ramakant Tripathi"),
    ("F", "Sunita Chaturvedi", "W/o", "Harish Chaturvedi"),
    ("M", "Brijmohan Kushwaha", "S/o", "Gopal Kushwaha"),
    ("F", "Kamlesh Rastogi", "D/o", "Brij Kishore Rastogi"),
    ("M", "Mahendra Bhadauria", "S/o", "Ranveer Bhadauria"),
    # Muslim
    ("M", "Mohammed Irfan Shaikh", "S/o", "Abdul Gafoor Shaikh"),
    ("F", "Rukhsana Begum", "W/o", "Noorulla Sharieff"),
    ("M", "S. A. Jabbar", "S/o", "S. Abdul Khuddus"),
    ("F", "Naseema Khanum", "D/o", "Anwar Basha"),
    ("M", "Nayaz Basha", "S/o", "Khader Basha"),
    # Christian
    ("F", "Jacintha D'Souza", "W/o", "Melwyn D'Souza"),
    ("M", "Jesuraj Savarimuthu", "S/o", "Savarimuthu"),
    ("M", "Eapen Vadakkemuri", "S/o", "Kuruvilla Vadakkemuri"),
    ("F", "Stella Fernandes", "D/o", "Benedict Fernandes"),
    ("M", "A. Visuvasam", "S/o", "Antonysamy"),
    # Sikh
    ("M", "Gurmukh Singh Dhaliwal", "S/o", "Nahar Singh Dhaliwal"),
    ("F", "Navpreet Kaur Khangura", "D/o", "Balkar Singh Khangura"),
    ("M", "Daljinder Singh Mangat", "S/o", "Ajmer Singh Mangat"),
]

# Real towns with their own PIN codes, so addresses look right to the detectors.
_TOWNS: dict[State, list[tuple[str, str]]] = {
    "Tamil Nadu": [
        ("Omalur, Salem", "636455"),
        ("Perundurai, Erode", "638052"),
        ("Annur, Coimbatore", "641653"),
        ("Melur, Madurai", "625106"),
        ("Manachanallur, Tiruchirappalli", "621005"),
    ],
    "Karnataka": [
        ("Vijayanagar, Bengaluru", "560040"),
        ("Yelahanka, Bengaluru", "560064"),
        ("Whitefield, Bengaluru", "560066"),
        ("Kyathsandra, Tumakuru", "572104"),
        ("Doddaballapura, Bengaluru Rural", "561203"),
    ],
}
# The Tamil Nadu board names its offices after places: the section office of the town, then the
# circle and distribution of the district. By PIN code, to match _TOWNS above.
TN_OFFICES = {
    "636455": ("OMALUR", "SALEM", "SALEM"),
    "638052": ("PERUNDURAI", "ERODE", "ERODE"),
    "641653": ("ANNUR", "COIMBATORE", "COIMBATORE"),
    "625106": ("MELUR", "MADURAI", "MADURAI"),
    "621005": ("MANACHANALLUR", "TIRUCHIRAPPALLI", "TIRUCHIRAPPALLI"),
}
_STREETS: dict[State, list[str]] = {
    "Tamil Nadu": [
        "Punnagai Street",
        "Thendral Nagar 2nd Street",
        "Vaanavil Avenue",
        "Malligai Garden Road",
        "Neythal Nagar Main Road",
    ],
    "Karnataka": [
        "3rd Cross, Hombelaku Layout",
        "2nd Main, Nisarga Nagar",
        "Sampige Garden Road",
        "5th Cross, Belli Modagalu Layout",
        "Ganjam Grove Road",
    ],
}
_BUILDINGS: dict[State, str] = {
    "Tamil Nadu": "Vaigai Enclave",
    "Karnataka": "Tungabhadra Residency",
}


@dataclass(frozen=True)
class Person:
    female: bool
    name: str
    relation: str
    relative: str
    age: int
    address: str
    pincode: str
    aadhaar: str
    pan: str
    phone: str


def make_people(rng: random.Random, count: int, state: State) -> list[Person]:
    """Different people every time, with no name or phone number used twice."""
    people = []
    phone_endings = rng.sample(range(100), count)
    for ending, row in zip(phone_endings, rng.sample(NAMES, count), strict=True):
        sex, name, relation, relative = row
        address, pincode = make_address(rng, state)
        people.append(
            Person(
                female=sex == "F",
                name=name,
                relation=relation,
                relative=relative,
                age=rng.randint(26, 74),
                address=address,
                pincode=pincode,
                aadhaar=make_aadhaar(rng),
                pan=make_pan(rng),
                phone=f"90000 000{ending:02}",
            )
        )
    return people


def make_address(rng: random.Random, state: State) -> tuple[str, str]:
    """An address and its PIN code. About half are flats, long enough to wrap onto a new line."""
    town, pincode = rng.choice(_TOWNS[state])
    door = f"No. {rng.randint(2, 180)}/{rng.randint(1, 9)}"
    if rng.random() < 0.5:
        flat = f"{rng.choice('ABC')}{rng.randint(1, 4)}"
        door = f"Flat {flat}, {_BUILDINGS[state]}, {door}"
    return f"{door}, {rng.choice(_STREETS[state])}, {town} - {pincode}", pincode


def digits(rng: random.Random, count: int) -> str:
    return "".join(rng.choices(string.digits, k=count))


def make_aadhaar(rng: random.Random) -> str:
    """Looks right but always fails the official checksum, so it was never issued."""
    while True:
        number = rng.choice("23456789") + digits(rng, 11)
        if not verhoeff.is_valid(number):
            return f"{number[:4]} {number[4:8]} {number[8:]}"


def make_pan(rng: random.Random) -> str:
    """The fourth letter gives the holder's type. No real type is D."""
    letters = rng.choices(string.ascii_uppercase, k=5)
    letters[3] = "D"
    return "".join(letters) + digits(rng, 4) + rng.choice(string.ascii_uppercase)


def make_gstin(rng: random.Random, pan: str, state_code: str = "33") -> str:
    """A tax number: the state's code (33 is Tamil Nadu, 29 Karnataka), the owner's fake PAN,
    then three characters."""
    return f"{state_code}{pan}1Z{rng.choice(string.ascii_uppercase)}"


def make_email(name: str) -> str:
    words = "".join(c if c.isalpha() else " " for c in name.lower().replace("'", "")).split()
    return ".".join(words) + "@example.com"


def make_ifsc(rng: random.Random) -> str:
    """Names a bank branch. No bank has the code ZZZZ."""
    return f"ZZZZ0{digits(rng, 6)}"


def make_bescom_account(rng: random.Random) -> str:
    return f"0000{digits(rng, 6)}"


def make_bescom_rr_number(rng: random.Random) -> str:
    return f"ZZ{digits(rng, 5)}"


def make_tangedco_consumer(rng: random.Random) -> str:
    return f"00-{digits(rng, 3)}-{digits(rng, 3)}-{digits(rng, 4)}"


def make_meter(rng: random.Random) -> str:
    return f"ZZ{digits(rng, 7)}"


def make_survey_numbers(rng: random.Random) -> tuple[str, str]:
    """A piece of land and the one next to it.

    Owners can be looked up online by survey number, so these start at 9000, higher than a
    village is likely to go.
    """
    survey, part = f"9{digits(rng, 3)}", rng.randint(1, 20)
    return tuple(f"{survey}/{n}{rng.choice(['', 'A', 'B', 'C'])}" for n in (part, part + 1))
