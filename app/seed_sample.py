import hashlib
import json
from datetime import datetime, timezone
from typing import Dict, List, Optional, Union

from app.db import Base, SessionLocal, engine
from app.db.models import (
    CorrectiveAction,
    Inspection,
    Restaurant,
    Review,
    RiskEvidence,
    RiskScoreHistory,
    SourceRefresh,
)

RESTAURANTS: List[Dict[str, Union[str, float, list, None]]] = [
    {
        "name": "Madhapur Bawarchi",
        "branch": "Ayyappa Society, Madhapur",
        "latitude": 17.450549,
        "longitude": 78.392724,
        "location_precision": "exact",
        "action": "Licence suspended on 20 November 2026; directed to stop operations.",
        "date": "2026-11-20",
        "findings": (
            "Reported findings: unhygienic kitchen, greasy floors and walls, a greasy "
            "chimney, cockroaches, gutka stains, an unhygienic refrigerator and "
            "improper waste segregation."
        ),
        "sources": "The News Minute, Deccan Chronicle, Times of India, The Hans India, Siasat",
        "source_urls": [
            "https://www.siasat.com/licences-of-matam-al-yamani-madhapur-bawarchi-halted-over-food-hygiene-3582899/",
            "https://www.thenewsminute.com/telangana/tg-safe-suspends-licences-of-four-hyderabad-eateries-over-food-safety-violations",
            "https://thesouthfirst.com/telangana/telangana-food-safety-teams-shut-four-eateries-in-hyderabads-cure-region-suspend-licences-of-four-others/",
            "https://www.deccanchronicle.com/southern-states/telangana/housefly-cockroach-infestations-found-in-raids-at-9-hyderabad-hotels-2006556",
        ],
        "review_urls": [
            "https://www.google.com/maps/search/?api=1&query=Madhapur+Bawarchi+Ayyappa+Society+Hyderabad",
            "https://www.zomato.com/hyderabad/restaurants?q=Madhapur%20Bawarchi",
        ],
        "reviews": (
            "Indexed customer reviews dated 5 November 2025 reportedly described "
            "food prepared long before serving and low quantity. Other indexed "
            "reviews mention chicken quantity and parking. One review listing had "
            "no accessible text. Customer opinions are not inspection findings."
        ),
        "review_source": "Indexed review summaries cited in supplied dataset",
    },
    {
        "name": "The Spice Kitchen (TSK)",
        "branch": "Kukatpally",
        "latitude": 17.49548,
        "longitude": 78.39965,
        "location_precision": "exact",
        "action": "Licence suspended on 20 November 2026; directed to stop operations.",
        "date": "2026-11-20",
        "findings": (
            "Reported findings: rat droppings in the storeroom, cockroaches, "
            "improper food segregation, damaged kitchen tiles and degraded food."
        ),
        "sources": "The News Minute, Telangana Today, The Times of India, The New Indian Express",
        "source_urls": [
            "https://www.siasat.com/licences-of-matam-al-yamani-madhapur-bawarchi-halted-over-food-hygiene-3582899/",
            "https://www.thenewsminute.com/telangana/tg-safe-suspends-licences-of-four-hyderabad-eateries-over-food-safety-violations",
            "https://thesouthfirst.com/telangana/telangana-food-safety-teams-shut-four-eateries-in-hyderabads-cure-region-suspend-licences-of-four-others/",
            "https://www.deccanchronicle.com/southern-states/telangana/housefly-cockroach-infestations-found-in-raids-at-9-hyderabad-hotels-2006556",
        ],
        "review_urls": [
            "https://eats.mapmyhyd.com/spot/tsk-the-spice-kitchen-kukatpally",
            "https://www.zomato.com/hyderabad/tsk-the-spice-kitchen-kukatpally/reviews",
            "https://www.district.in/dining/hyderabad/tsk-the-spice-kitchen-kukatpally",
        ],
        "reviews": (
            "Indexed reviews described poor food quality, taste, freshness and "
            "service; examples included sticky pulao, undercooked chicken, "
            "disappointing biryani and unavailable menu items. Other reviewers "
            "praised the food and apricot delight. Relative review dates are "
            "preserved as stated in the supplied dataset."
        ),
        "review_source": "Book Table and other indexed review listings cited in supplied dataset",
    },
    {
        "name": "Mataam Al Yamani Arabian Restaurant",
        "branch": "Tolichowki",
        "latitude": 17.40385,
        "longitude": 78.40514,
        "location_precision": "exact",
        "action": "Licence suspended after an inspection on 20 November 2026; directed to stop operations.",
        "date": "2026-11-20",
        "findings": (
            "Reported findings: unhygienic kitchen and storeroom, heavy cockroach "
            "infestation, pests in food articles, labelling violations, damaged "
            "flooring, flaky walls and synthetic food colours in prepared food."
        ),
        "sources": "The News Minute, Deccan Chronicle, Times of India, Telangana Today, Hyderabad Mail",
        "source_urls": [
            "https://www.siasat.com/licences-of-matam-al-yamani-madhapur-bawarchi-halted-over-food-hygiene-3582899/",
            "https://www.thenewsminute.com/telangana/tg-safe-suspends-licences-of-four-hyderabad-eateries-over-food-safety-violations",
            "https://thesouthfirst.com/telangana/telangana-food-safety-teams-shut-four-eateries-in-hyderabads-cure-region-suspend-licences-of-four-others/",
            "https://www.deccanchronicle.com/southern-states/telangana/housefly-cockroach-infestations-found-in-raids-at-9-hyderabad-hotels-2006556",
        ],
        "review_urls": [
            "https://www.google.com/maps/search/?api=1&query=Mataam+Al+Yamani+Arabian+Restaurant+Tolichowki+Hyderabad",
            "https://www.zomato.com/hyderabad/restaurants?q=Mataam%20Al%20Yamani",
        ],
        "reviews": (
            "Indexed reviews were mixed: some praised mandi, grilled chicken and "
            "taste, while others criticized mandi authenticity and portion value. "
            "The supplied dataset lists platform ratings around 4.1–4.2/5; "
            "ratings are platform-specific snapshots."
        ),
        "review_source": "Zomato and other indexed review listings cited in supplied dataset",
    },
    {
        "name": "Annapurna Caterers",
        "branch": "Chandanagar",
        "latitude": 17.49500,
        "longitude": 78.32400,
        "location_precision": "approximate",
        "action": "Food licence suspended on 20 November 2026; directed to stop operations.",
        "date": "2026-11-20",
        "findings": (
            "Reported findings: cobwebs, pest activity, smoke-stained walls, an "
            "untidy grinding area and unhygienic ice-cream storage boxes. Medical "
            "examination, food-testing, water-testing and pest-control records "
            "were reportedly missing."
        ),
        "sources": "The News Minute, Deccan Chronicle, Times of India, Telangana Today, Hyderabad Mail",
        "source_urls": [
            "https://www.siasat.com/licences-of-matam-al-yamani-madhapur-bawarchi-halted-over-food-hygiene-3582899/",
            "https://www.thenewsminute.com/telangana/tg-safe-suspends-licences-of-four-hyderabad-eateries-over-food-safety-violations",
            "https://thesouthfirst.com/telangana/telangana-food-safety-teams-shut-four-eateries-in-hyderabads-cure-region-suspend-licences-of-four-others/",
            "https://www.deccanchronicle.com/southern-states/telangana/housefly-cockroach-infestations-found-in-raids-at-9-hyderabad-hotels-2006556",
        ],
        "review_urls": [
            "https://www.google.com/maps/search/?api=1&query=Annapurna+Caterers+Chandanagar+Hyderabad",
        ],
        "reviews": (
            "Indexed reviews dated 6 March 2026 and 24 November 2023 praised "
            "flavour, freshness, taste, quantity and pricing. Listings showed "
            "different ratings and counts (about 4.4/201 and 4.6/56); these "
            "profiles should not be merged as one verified listing."
        ),
        "review_source": "Justdial and other indexed review listings cited in supplied dataset",
    },
    {
        "name": "Mehfil Restaurant",
        "branch": "Balkampet",
        "latitude": 17.44889,
        "longitude": 78.44962,
        "location_precision": "exact",
        "action": "Improvement notice reported on 20 November 2026; re-inspection was planned. The dataset does not report a licence suspension.",
        "date": "2026-11-20",
        "findings": (
            "The supplied dataset describes an improvement notice to rectify "
            "inspection lapses and a planned follow-up inspection. It does not "
            "establish detailed outlet-specific findings beyond unhygienic "
            "conditions; broader drive findings are not attributed to this outlet."
        ),
        "sources": "The South First, The News Minute, Times of India, The Hans India",
        "source_urls": [
            "https://www.en.etemaaddaily.com/world/hyderabad/tg-safe-suspends-licences-of-four-hyderabad-eateries-shuts-two-others:10038",
            "https://www.en.etemaaddaily.com/world/hyderabad/tg-safe-suspends-fssai-licences-of-eateries-over-food-safety-violations:9908",
            "https://www.deccanchronicle.com/southern-states/telangana/housefly-cockroach-infestations-found-in-raids-at-9-hyderabad-hotels-2006556",
        ],
        "review_urls": [
            "https://restaurant-guru.in/Mehfil-Restaurant-Hyderabad-11",
            "https://www.justdial.com/mr/Hyderabad/South-Indian-Restaurants-in-Balkampet/nct-10445766",
            "https://www.zomato.com/hyderabad/mehfil-restaurant-ameerpet",
        ],
        "reviews": (
            "Indexed reviews reported concerns about order accuracy, biryani "
            "taste and freshness, excessive spice, seafood starters and delivery. "
            "Other reviews praised biryani while noting portion concerns. "
            "Platform ratings vary."
        ),
        "review_source": "Zomato, Magicpin and other indexed review listings cited in supplied dataset",
    },
    {
        "name": "Raju Gari Biryani",
        "branch": "Chaitanyapuri",
        "latitude": 17.37233,
        "longitude": 78.53237,
        "location_precision": "exact",
        "action": "Show-cause notice reported on 20 November 2026 for serious violations, including operating without the required food licence; this was not a reported licence suspension.",
        "date": "2026-11-20",
        "findings": (
            "The supplied dataset attributes the show-cause notice to operating "
            "without a valid food licence. Other hygiene findings from the wider "
            "inspection drive are not established specifically for this outlet."
        ),
        "sources": "The News Minute, The South First, Times of India, Telangana Today, Hyderabad Mail",
        "reviews": (
            "Indexed reviews reported missing or incorrect meat, poor taste and "
            "seasoning, inadequate portions, overcooked rice, spoiled food and "
            "undercooked chicken. The supplied dataset lists a Magicpin snapshot "
            "around 3.6/5 from 351 ratings; these are customer allegations."
        ),
        "review_source": "Magicpin and RestaurantGuru review listings cited in supplied dataset",
    },
    {
        "name": "Swaad Spicy",
        "branch": "Nagole",
        "latitude": 17.36200,
        "longitude": 78.56300,
        "location_precision": "approximate",
        "action": "Show-cause notice reported on 20 November 2026 for serious violations, including operating without the required FSSAI licence; this was not a reported licence suspension.",
        "date": "2026-11-20",
        "findings": (
            "The supplied dataset reports a planned show-cause notice for "
            "operating without a valid food licence. It does not establish "
            "additional outlet-specific hygiene findings."
        ),
        "sources": "The News Minute, The South First, Times of India, Telangana Today, Etemaad Daily",
        "reviews": (
            "Reliable outlet-specific review text was not available in the "
            "supplied dataset. One indexed listing showed approximately 4.0/5 "
            "from 9 delivery ratings; this small, platform-specific snapshot "
            "is not an independently verified food-safety signal."
        ),
        "review_source": "Zomato listing cited in supplied dataset",
    },
    {
        "name": "Al Kareem Bakers",
        "branch": "Tolichowki",
        "latitude": 17.40347,
        "longitude": 78.40836,
        "location_precision": "exact",
        "action": "Premises sealed on 20 November 2026 for operating without the required FSSAI licence or registration in unhygienic conditions.",
        "date": "2026-11-20",
        "findings": (
            "The supplied dataset confirms the reported sealing and planned "
            "further proceedings. It cautions that wider inspection-drive "
            "hygiene findings should not all be attributed to this bakery."
        ),
        "sources": "The News Minute, The South First, Times of India, Hyderabad Mail, The Hans India",
        "reviews": (
            "Recent establishment-specific review text, ratings and dates could "
            "not be reliably matched in the supplied dataset; similarly named "
            "businesses were excluded."
        ),
        "review_source": "Review coverage note in supplied dataset",
    },
    {
        "name": "Alpha Hotel & Stores and Lodge",
        "branch": "Secunderabad",
        "latitude": 17.43441,
        "longitude": 78.50072,
        "location_precision": "exact",
        "action": "Licence suspended on 18 November 2026; ordered to immediately stop operations.",
        "date": "2026-11-18",
        "findings": (
            "Reported findings: peeling paint on walls, ceilings and exhaust "
            "systems; clogged drains with food waste; bird droppings near the "
            "storeroom exhaust; unclean washrooms; newspapers used to wrap food; "
            "houseflies and cockroaches. Reports described this as a repeat suspension."
        ),
        "sources": "The New Indian Express, Deccan Chronicle, Hyderabad Mail, The Daily Pioneer",
        "reviews": (
            "Indexed reviews were mixed. Negative reviews alleged declining "
            "biryani quality, poor food and hygiene concerns; other reviews "
            "praised affordability and convenience. These are customer opinions, "
            "not verified inspection evidence."
        ),
        "review_source": "Google review aggregations and Wanderlog cited in supplied dataset",
    },
    {
        "name": "Laham House",
        "branch": "Jubilee Hills",
        "latitude": 17.43200,
        "longitude": 78.40700,
        "location_precision": "approximate",
        "action": "Licence suspension and immediate cessation of operations were reported as part of the November 2026 inspection drive.",
        "date": None,
        "findings": (
            "The supplied dataset reports the suspension but does not establish "
            "specific inspection findings for this outlet. Findings reported "
            "across the wider drive are not attributed to Laham House."
        ),
        "sources": "The New Indian Express, The Daily Pioneer, Times of India, Siasat",
        "reviews": (
            "Two indexed Reddit reviews dated 30 October and 1 November 2026 "
            "praised mutton dishes, biryani and desserts. These are individual "
            "customer experiences and do not establish food-safety conditions."
        ),
        "review_source": "Reddit posts cited in supplied dataset",
    },
    {
        "name": "Azebo / Aeezebo The Royal Arabian Restaurant",
        "branch": "Rethibowli",
        "latitude": 17.3962175,
        "longitude": 78.4240651,
        "location_precision": "exact",
        "action": "Licence suspended on 31 October 2026; directed to stop operations.",
        "date": "2026-10-31",
        "findings": (
            "Outlet-specific reported findings: cockroaches in the drinking-water "
            "tank, kitchen, freezer doors and walls; fungal contamination in "
            "vegetables; dirty refrigerators; improper vegetarian/non-vegetarian "
            "storage; and mayonnaise made with raw eggs."
        ),
        "sources": "The South First, Telangana Today, Dakshin News, Urban Acres",
        "source_urls": [
            "https://newsmeter.in/hyderabad/shah-ghouse-to-raghavendra-udipi-14-hyderabad-eateries-licences-suspended-by-tgsafe-778465",
            "https://munsifdaily.com/tg-safe-suspends-fssai-licences-of-14-hyderabad-eateries-over-food-safety-violations/",
            "https://thesouthfirst.com/telangana/shah-ghouse-hotel-nayaab-among-14-hyderabad-restaurants-suspended-taj-falaknuma-palace-served-notice-over-food-safety-violations/",
            "https://www.dakshin.news/article/hyderabad-food-safety-crackdown-licences-of-14-restaurants-suspended-544-kg-of-unsafe-food-destroyed",
            "https://urbanacres.in/hyderabad-restaurant-licences-suspended-after-major-food-safety-lapses/",
        ],
        "review_urls": [
            "https://www.zomato.com/hyderabad/aazebo-the-royal-arabian-restaurant-lakdikapul",
            "https://www.swiggy.com/city/hyderabad/aazebo-the-royal-arabian-restaurant-tolichowki-rest761225",
            "https://www.google.com/maps/search/?api=1&query=Aeezebo+The+Royal+Arabian+Restaurant+Rethibowli+Hyderabad",
        ],
        "reviews": (
            "The supplied dataset lists platform-specific rating snapshots: "
            "Zomato 3.8/5 dine-in (20 ratings), 4.3/5 delivery (3,283 ratings), "
            "and Swiggy about 4.0/5 (3.8k+ ratings). Individual recent review "
            "text could not be reliably verified."
        ),
        "review_source": "Zomato and Swiggy listing snapshots cited in supplied dataset",
    },
    {
        "name": "Shah Ghouse Cafe",
        "branch": "Shalibanda",
        "latitude": 17.34796,
        "longitude": 78.47083,
        "location_precision": "exact",
        "action": "Licence suspended on 31 October 2026 following the TG SAFE inspection drive.",
        "date": "2026-10-31",
        "findings": (
            "Outlet-specific reported findings: broken walls, dusty and rusty "
            "ceilings, houseflies, rotten fruits and lemons, expired food, "
            "pest-affected ingredients and fungal contamination. Reports also "
            "mentioned improper food covering and missing records."
        ),
        "sources": "The South First, Telangana Tribune, Siasat, Hyderabad Mail",
        "source_urls": [
            "https://newsmeter.in/hyderabad/shah-ghouse-to-raghavendra-udipi-14-hyderabad-eateries-licences-suspended-by-tgsafe-778465",
            "https://www.siasat.com/hotel-nayaab-among-14-eateries-to-shut-after-food-safety-raid-3567659/",
            "https://thesouthfirst.com/telangana/shah-ghouse-hotel-nayaab-among-14-hyderabad-restaurants-suspended-taj-falaknuma-palace-served-notice-over-food-safety-violations/",
            "https://www.telanganatribune.com/tg-safe-suspends-licences-of-14-hyderabad-restaurants-including-shah-ghouse-and-hotel-nayaab-over-unhygienic-kitchens/",
            "https://munsifdaily.com/tg-safe-suspends-fssai-licences-of-14-hyderabad-eateries-over-food-safety-violations/",
        ],
        "review_urls": [
            "https://www.zomato.com/hyderabad/shah-ghouse-hotel-restaurant-charminar",
            "https://www.zomato.com/hyderabad/shah-ghouse-hotel-restaurant-charminar/reviews",
            "https://www.google.com/maps/search/?api=1&query=Shah+Ghouse+Cafe+Shalibanda+Hyderabad",
        ],
        "reviews": (
            "Supplied listing snapshots show Zomato ratings of about 4.3/5 "
            "dine-in (3,556 ratings) and 4.5/5 delivery (162.9k ratings). "
            "Indexed review summaries were mixed, including positive overall "
            "feedback and unverified complaints about chicken quality, spice "
            "and stale meat."
        ),
        "review_source": "Zomato and indexed review summaries cited in supplied dataset",
    },
    {
        "name": "Lucky Restaurant",
        "branch": "Santosh Nagar",
        "latitude": 17.36900,
        "longitude": 78.50700,
        "location_precision": "approximate",
        "action": "Licence suspended on 31 October 2026 during the TG SAFE food-safety enforcement drive.",
        "date": "2026-10-31",
        "findings": (
            "Outlet-specific reported findings: greasy exhaust systems, poor "
            "drainage and stagnant wastewater mixed with food debris, spoiled "
            "vegetables, expired stock, waste stored near ingredients and "
            "suspected repeated reuse of cooking oil."
        ),
        "sources": "The South First, Telangana Tribune, Hyderabad Mail, Urban Acres",
        "source_urls": [
            "https://newsmeter.in/hyderabad/shah-ghouse-to-raghavendra-udipi-14-hyderabad-eateries-licences-suspended-by-tgsafe-778465",
            "https://www.siasat.com/hotel-nayaab-among-14-eateries-to-shut-after-food-safety-raid-3567659/",
            "https://thesouthfirst.com/telangana/shah-ghouse-hotel-nayaab-among-14-hyderabad-restaurants-suspended-taj-falaknuma-palace-served-notice-over-food-safety-violations/",
            "https://www.telanganatribune.com/tg-safe-suspends-licences-of-14-hyderabad-restaurants-including-shah-ghouse-and-hotel-nayaab-over-unhygienic-kitchens/",
            "https://www.dakshin.news/article/hyderabad-food-safety-crackdown-licences-of-14-restaurants-suspended-544-kg-of-unsafe-food-destroyed",
        ],
        "review_urls": [
            "https://www.google.com/maps/search/?api=1&query=Lucky+Restaurant+Santosh+Nagar+Hyderabad",
            "https://www.zomato.com/hyderabad/restaurants?q=Lucky%20Restaurant%20Santosh%20Nagar",
        ],
        "reviews": (
            "Indexed reviews were mixed. Complaints alleged poor or stale food, "
            "bad biryani, hard rumali roti, small portions and slow service; "
            "other reviews praised taste, service, quantity and value. These "
            "are customer opinions and allegations."
        ),
        "review_source": "Zomato, Justdial and District reviews cited in supplied dataset",
    },
    {
        "name": "Mukkaram / Mukarram",
        "branch": "Branch unverified",
        "latitude": None,
        "longitude": None,
        "location_precision": "unknown",
        "aliases": ["Mukarram"],
        "action": None,
        "date": None,
        "findings": (
            "The supplied research did not verify a matching recent TG SAFE/FSSAI "
            "record or news report. The exact establishment, spelling and branch "
            "remain uncertain; no enforcement finding is attached."
        ),
        "sources": "No matching recent news or official source verified",
        "source_urls": [],
        "reviews": (
            "Search links are provided for discovery only. No reviews are attached "
            "because the exact establishment and branch could not be verified."
        ),
        "review_source": "Unverified Google Maps and Zomato searches",
        "review_urls": [
            "https://www.google.com/maps/search/?api=1&query=Mukarram+restaurant+Hyderabad",
            "https://www.zomato.com/hyderabad/restaurants?q=Mukarram",
        ],
    },
]

_PREVIOUS_SAMPLE_RESTAURANT_NAMES = {
    "Jewel of Nizam - The Minar",
    "Bidri",
    "Cafe Bahar",
    "Parampara - Flavours Of India",
    "Exotica",
    "Levant® Restaurant",
    "The Nawaab's Restaurant",
    "Kebapci",
    "Adi",
    "Peshawri",
    "Hotel Nayaab",
    "Shah Ghouse Hotel - Falaknuma Road",
    "Charminar Saffron Kitchen",
    "Sample Charminar Saffron Kitchen",
    "Jubilee Tamarind Table",
    "Sample Jubilee Tamarind Table",
    "Hussain Sagar Dosa House",
    "Sample Hussain Sagar Dosa House",
    "Banjara Millet & Mint",
    "Sample Banjara Millet & Mint",
    "Deccan Copper Ladle",
    "Sample Deccan Copper Ladle",
    "Tank Bund Pepper Kitchen",
    "Sample Tank Bund Pepper Kitchen",
    "Golconda Banyan Kitchen",
    "Sample Golconda Banyan Kitchen",
    "Old City Idli House",
    "Sample Old City Idli House",
    "Falaknuma Tiffin Room",
    "Sample Falaknuma Tiffin Room",
    "Madhapur Harvest Bowl",
    "Sample Madhapur Harvest Bowl",
}
_PREVIOUS_SEED_SOURCE_URLS = {
    (
        "https://www.justdial.com/Hyderabad/Hotel-Nayaab-Near-Chatta-Bazaar-"
        "Afzal-Gunj/040PXX40-XX40-001108864323-W7K5_BZDET"
    ),
    (
        "https://www.google.com/maps/place/Shah+Ghouse+Hotel/data=!4m7!3m6!"
        "1s0x3bcb97f722df77d9:0xa45950be8819ae84!8m2!3d17.3479571!"
        "4d78.4709613!16s%2Fg%2F11f125d7bz"
    ),
}


def seed_sample_data() -> Dict[str, int]:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    inserted_restaurants = 0
    inserted_evidence = 0
    try:
        _remove_previous_sample_restaurants(db)

        for item in RESTAURANTS:
            restaurant = (
                db.query(Restaurant)
                .filter(Restaurant.name == item["name"])
                .first()
            )
            if restaurant is None:
                restaurant = Restaurant(
                    name=item["name"],
                    branch_name=str(item["branch"]),
                    address=str(item["branch"]),
                    city="Hyderabad",
                    state="Telangana",
                    country="India",
                    aliases=json.dumps(item.get("aliases", [])),
                    latitude=(
                        float(item["latitude"])
                        if item["latitude"] is not None
                        else None
                    ),
                    longitude=(
                        float(item["longitude"])
                        if item["longitude"] is not None
                        else None
                    ),
                    location_precision=str(item["location_precision"]),
                    created_at=_utcnow(),
                )
                db.add(restaurant)
                inserted_restaurants += 1
            else:
                restaurant.branch_name = str(item["branch"])
                restaurant.address = str(item["branch"])
                restaurant.city = "Hyderabad"
                restaurant.state = "Telangana"
                restaurant.country = "India"
                restaurant.aliases = json.dumps(item.get("aliases", []))
                if (
                    item["latitude"] is not None
                    and item["longitude"] is not None
                    and restaurant.location_precision != "exact"
                ):
                    restaurant.latitude = float(item["latitude"])
                    restaurant.longitude = float(item["longitude"])
                    restaurant.location_precision = str(item["location_precision"])
                elif item["latitude"] is None and not restaurant.has_valid_coordinates:
                    restaurant.latitude = None
                    restaurant.longitude = None
                    restaurant.location_precision = "unknown"

        db.flush()
        for item in RESTAURANTS:
            restaurant = (
                db.query(Restaurant)
                .filter(Restaurant.name == item["name"])
                .one()
            )
            inserted_evidence += _seed_restaurant_evidence(db, restaurant, item)

        db.commit()
        return {
            "restaurants_added": inserted_restaurants,
            "evidence_records_added": inserted_evidence,
            "restaurants_total": len(RESTAURANTS),
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _seed_restaurant_evidence(db, restaurant: Restaurant, item: dict) -> int:
    event_date = _parse_date(item.get("date"))
    incident_key = hashlib.sha256(
        f"tg-safe|{restaurant.name}|{item.get('date') or 'november-2026'}".encode("utf-8")
    ).hexdigest()
    if item.get("action"):
        report_summary = (
            f"{item['action']} {item['findings']} "
            f"News sources named in the supplied dataset: {item['sources']}. "
            "The supplied research did not include a direct TG SAFE record. "
            "This entry is unverified; HygieneRadar's provisional confidence "
            "input of 60/100 is a project assumption, not a score published by "
            "the sources."
        )
        inserted = _add_evidence(
            db,
            restaurant,
            record_key="enforcement",
            source_type="news",
            title=f"Reported TG SAFE action: {restaurant.name}",
            summary=report_summary,
            category="food_safety_enforcement",
            source_name=f"TG SAFE action as reported by {item['sources']}",
            source_urls=item.get("source_urls", []),
            occurred_at=event_date or _utcnow(),
            incident_at=event_date,
            incident_key=incident_key,
            evidence_status="UNVERIFIED",
            confidence_score=60,
        )
    else:
        inserted = _add_evidence(
            db,
            restaurant,
            record_key="enforcement",
            source_type="public_report",
            title="Unverified restaurant lead",
            summary=str(item["findings"]),
            category="coverage_status",
            source_name="User-provided research; establishment not verified",
            source_urls=item.get("source_urls", []),
            occurred_at=_utcnow(),
            evidence_status="UNVERIFIED",
            confidence_score=None,
        )
    review_summary = item.get("reviews")
    if review_summary:
        review_links_note = (
            "Links are the listings/searches provided with the supplied research."
            if item.get("review_urls")
            else "No direct review listing URLs were supplied."
        )
        inserted += _add_evidence(
            db,
            restaurant,
            record_key="reviews",
            source_type="public_report",
            title="Public review and rating summary",
            summary=(
                f"{review_summary} The review content and allegations are not "
                f"independently verified. {review_links_note}"
            ),
            category="customer_feedback",
            source_name=str(item.get("review_source") or "Review coverage note in supplied dataset"),
            source_urls=item.get("review_urls", []),
            occurred_at=_utcnow(),
            evidence_status="UNVERIFIED",
            confidence_score=None,
        )
    return inserted


def _add_evidence(
    db,
    restaurant: Restaurant,
    *,
    record_key: str,
    source_type: str,
    title: str,
    summary: str,
    category: str,
    source_name: str,
    source_urls: List[str],
    occurred_at: datetime,
    evidence_status: str,
    incident_key: Optional[str] = None,
    incident_at: Optional[datetime] = None,
    confidence_score: Optional[int] = None,
) -> int:
    dedupe_key = hashlib.sha256(
        f"hygieneradar-pdf-dataset-v1|{restaurant.name}|{record_key}".encode("utf-8")
    ).hexdigest()
    evidence = (
        db.query(RiskEvidence)
        .filter(
            RiskEvidence.restaurant_id == restaurant.id,
            RiskEvidence.dedupe_key == dedupe_key,
        )
        .first()
    )
    retrieved_at = _utcnow()
    unique_urls = list(dict.fromkeys(source_urls or []))
    values = {
        "source_type": source_type,
        "title": title[:200],
        "summary": summary,
        "category": category,
        "source_name": source_name[:160],
        "source_url": unique_urls[0] if unique_urls else None,
        "corroborating_urls": (
            json.dumps(unique_urls[1:]) if len(unique_urls) > 1 else None
        ),
        "occurred_at": occurred_at,
        "incident_at": incident_at,
        "branch_name": restaurant.branch_name,
        "evidence_status": evidence_status,
        "matching_confidence": 100,
        "incident_key": incident_key,
        "retrieved_at": retrieved_at,
        "verified": False,
        "confidence_score": confidence_score,
    }
    if evidence is not None:
        for field, value in values.items():
            setattr(evidence, field, value)
        return 0

    db.add(
        RiskEvidence(
            restaurant_id=restaurant.id,
            dedupe_key=dedupe_key,
            **values,
        )
    )
    return 1


def _remove_previous_sample_restaurants(db) -> None:
    previous_restaurants = (
        db.query(Restaurant)
        .filter(Restaurant.name.in_(_PREVIOUS_SAMPLE_RESTAURANT_NAMES))
        .all()
    )
    for restaurant in previous_restaurants:
        if (
            restaurant.owner_id is not None
            or db.query(Inspection.id).filter_by(restaurant_id=restaurant.id).first()
            or db.query(Review.id).filter_by(restaurant_id=restaurant.id).first()
            or db.query(CorrectiveAction.id)
            .filter_by(restaurant_id=restaurant.id)
            .first()
        ):
            continue

        evidence = (
            db.query(RiskEvidence)
            .filter_by(restaurant_id=restaurant.id)
            .all()
        )
        if any(
            item.source_url not in _PREVIOUS_SEED_SOURCE_URLS
            for item in evidence
        ):
            continue

        db.query(RiskEvidence).filter_by(restaurant_id=restaurant.id).delete(
            synchronize_session=False
        )
        db.query(SourceRefresh).filter_by(restaurant_id=restaurant.id).delete(
            synchronize_session=False
        )
        db.query(RiskScoreHistory).filter_by(restaurant_id=restaurant.id).delete(
            synchronize_session=False
        )
        db.delete(restaurant)


def _parse_date(value: Optional[str]) -> Optional[datetime]:
    if value is None:
        return None
    return datetime.strptime(value, "%Y-%m-%d")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


if __name__ == "__main__":
    print(seed_sample_data())
