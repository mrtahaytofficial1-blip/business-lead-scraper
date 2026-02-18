import httpx
import asyncio
import re
import os
from typing import List, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
import pandas as pd

app = FastAPI(title="Business Lead Scraper API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

latest_search_results = []
latest_requested_limit = 20

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, "..", "frontend")


class LeadRequest(BaseModel):
    category: str
    country: str
    city: str
    limit: int = 20


CATEGORY_MAP = {
    "restaurants": "amenity=restaurant",
    "restaurant": "amenity=restaurant",
    "cafes": "amenity=cafe",
    "cafe": "amenity=cafe",
    "coffee shop": "amenity=cafe",
    "coffee shops": "amenity=cafe",
    "hotels": "tourism=hotel",
    "hotel": "tourism=hotel",
    "hospitals": "amenity=hospital",
    "hospital": "amenity=hospital",
    "pharmacies": "amenity=pharmacy",
    "pharmacy": "amenity=pharmacy",
    "schools": "amenity=school",
    "school": "amenity=school",
    "banks": "amenity=bank",
    "bank": "amenity=bank",
    "gyms": "leisure=fitness_centre",
    "gym": "leisure=fitness_centre",
    "fitness": "leisure=fitness_centre",
    "fitness centre": "leisure=fitness_centre",
    "fitness center": "leisure=fitness_centre",
    "supermarkets": "shop=supermarket",
    "supermarket": "shop=supermarket",
    "dentists": "amenity=dentist",
    "dentist": "amenity=dentist",
    "doctors": "amenity=doctors",
    "doctor": "amenity=doctors",
    "bars": "amenity=bar",
    "bar": "amenity=bar",
    "pub": "amenity=pub",
    "pubs": "amenity=pub",
    "cinemas": "amenity=cinema",
    "cinema": "amenity=cinema",
    "bakeries": "shop=bakery",
    "bakery": "shop=bakery",
    "clothing": "shop=clothes",
    "clothes": "shop=clothes",
    "electronics": "shop=electronics",
    "fuel": "amenity=fuel",
    "gas station": "amenity=fuel",
    "atm": "amenity=atm",
    "parking": "amenity=parking",
    "library": "amenity=library",
    "libraries": "amenity=library",
    "veterinary": "amenity=veterinary",
    "vet": "amenity=veterinary",
    "beauty salon": "shop=beauty",
    "beauty salons": "shop=beauty",
    "salon": "shop=beauty",
    "salons": "shop=beauty",
    "hair salon": "shop=hairdresser",
    "hairdresser": "shop=hairdresser",
    "spa": "leisure=spa",
    "spas": "leisure=spa",
    "lawyers": "office=lawyer",
    "lawyer": "office=lawyer",
    "accountants": "office=accountant",
    "accountant": "office=accountant",
    "real estate": "office=estate_agent",
}

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

COUNTRY_NAME_MAP = {
    "USA": "United States",
    "UK": "United Kingdom",
    "UAE": "United Arab Emirates",
    "Canada": "Canada",
    "Australia": "Australia",
    "Germany": "Germany",
    "France": "France",
    "India": "India",
    "Pakistan": "Pakistan",
    "Saudi Arabia": "Saudi Arabia",
}

# Fake email domains to ignore
FAKE_EMAIL_DOMAINS = {
    "example.com", "example.org", "test.com", "sentry.io", "wixpress.com",
    "squarespace.com", "shopify.com", "amazonaws.com", "cloudflare.com",
    "google.com", "facebook.com", "twitter.com", "instagram.com",
    "placeholder.com", "domain.com", "email.com", "noreply.com",
    "mailchimp.com", "sendgrid.com", "no-reply.com", "wordpress.com"
}


def get_tag_filter(category: str) -> str:
    cat_lower = category.strip().lower()
    osm_tag = CATEGORY_MAP.get(cat_lower)
    if osm_tag:
        tag_key, tag_value = osm_tag.split("=")
        return f'["{tag_key}"="{tag_value}"]'
    else:
        # Try amenity first, then shop, then leisure
        return f'["amenity"="{cat_lower}"]'


async def get_area_bbox(city: str, country: str) -> Optional[tuple]:
    country_full = COUNTRY_NAME_MAP.get(country, country)
    async with httpx.AsyncClient(timeout=15.0) as client:
        params = {
            "q": f"{city}, {country_full}",
            "format": "json",
            "limit": 1,
            "addressdetails": 0,
        }
        headers = {"User-Agent": "BusinessLeadScraper/2.0"}
        try:
            resp = await client.get(NOMINATIM_URL, params=params, headers=headers)
            if resp.status_code != 200 or not resp.json():
                return None
            place = resp.json()[0]
            lat = float(place.get("lat", 0))
            lon = float(place.get("lon", 0))
            # Use larger bounding box to get more results
            delta = 0.15  # ~16km radius - much larger than before (was 0.02)
            return (lat - delta, lon - delta, lat + delta, lon + delta)
        except Exception:
            return None


def build_overpass_query(tag_filter: str, bbox: tuple, fetch_limit: int) -> str:
    south, west, north, east = bbox
    # Fetch more than needed since we'll filter
    return f"""
[out:json][timeout:90];
(
  node{tag_filter}({south},{west},{north},{east});
  way{tag_filter}({south},{west},{north},{east});
  relation{tag_filter}({south},{west},{north},{east});
);
out body {fetch_limit};
""".strip()


def extract_email_from_text(text: str) -> Optional[str]:
    """Extract first valid email from text, looking for context clues."""
    # Common regex pattern
    pattern = r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}'
    
    # Priority 1: Check near "Email:", "E-mail:", "Contact:"
    for label in ["Email:", "E-mail:", "Contact:"]:
        label_idx = text.find(label)
        if label_idx != -1:
            # Look at 100 chars after the label
            snippet = text[label_idx:label_idx + 100]
            emails = re.findall(pattern, snippet)
            for email in emails:
                domain = email.split('@')[1].lower()
                if domain not in FAKE_EMAIL_DOMAINS and "no-reply" not in email.lower() and "noreply" not in email.lower():
                    return email.lower()

    # Priority 2: General search
    emails = re.findall(pattern, text)
    for email in emails:
        domain = email.split('@')[1].lower()
        if domain not in FAKE_EMAIL_DOMAINS and "no-reply" not in email.lower() and "noreply" not in email.lower():
            return email.lower()
    return None


async def scrape_email_from_website(website: str) -> Optional[str]:
    """Try to scrape email from business website with retries and subpage checking."""
    if not website or website == "N/A":
        return None

    # Ensure proper URL format
    if not website.startswith("http"):
        website = "https://" + website

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    base_urls = [website]
    # If the URL doesn't have www. and it's a domain, try adding it
    url_parts = website.split("://")
    if len(url_parts) > 1 and not url_parts[1].startswith("www."):
        base_urls.append(url_parts[0] + "://www." + url_parts[1])

    async with httpx.AsyncClient(timeout=10.0, follow_redirects=True, verify=False) as client:
        for base_url in base_urls:
            pages_to_try = [
                base_url.rstrip("/"),
                base_url.rstrip("/") + "/contact",
                base_url.rstrip("/") + "/contact-us",
                base_url.rstrip("/") + "/about",
                base_url.rstrip("/") + "/about-us"
            ]
            
            for url in pages_to_try:
                try:
                    resp = await client.get(url, headers=headers)
                    if resp.status_code == 200:
                        text = resp.text
                        # Look for mailto links first (most reliable)
                        mailto_pattern = r'mailto:([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})'
                        mailto_matches = re.findall(mailto_pattern, text)
                        for email in mailto_matches:
                            domain = email.split('@')[1].lower()
                            if domain not in FAKE_EMAIL_DOMAINS and "noreply" not in email.lower():
                                return email.lower()
                        
                        # Then try general email pattern with context
                        email = extract_email_from_text(text)
                        if email:
                            return email
                except Exception:
                    continue
            
    return None


def extract_lead_raw(element: dict, category: str, city: str, country: str) -> dict:
    """Extract all available data from OSM element."""
    tags = element.get("tags", {})

    addr_parts = []
    for key in ["addr:housenumber", "addr:street", "addr:city", "addr:postcode"]:
        val = tags.get(key)
        if val:
            addr_parts.append(val)
    address = ", ".join(addr_parts) if addr_parts else ""

    website = tags.get("website", tags.get("contact:website", ""))
    # Clean up website
    if website and not website.startswith("http"):
        website = "https://" + website

    return {
        "name": tags.get("name", ""),
        "address": address,
        "phone": tags.get("phone", tags.get("contact:phone", tags.get("tel", ""))),
        "website": website,
        "email": tags.get("email", tags.get("contact:email", "")),
        "opening_hours": tags.get("opening_hours", ""),
        "category": category.title(),
        "city": city.title(),
        "country": country,
    }


def is_field_valid(value: str) -> bool:
    """Check if a field has real data."""
    if not value:
        return False
    cleaned = value.strip().upper()
    return cleaned not in ('N/A', 'UNNAMED', '', 'NONE', 'NULL')


def is_verified_lead(lead: dict) -> bool:
    """
    A lead is verified ONLY if it has ALL of:
    - name, address, phone, website, email
    Opening hours is OPTIONAL (not required)
    """
    return (
        is_field_valid(lead.get('name', '')) and
        is_field_valid(lead.get('address', '')) and
        is_field_valid(lead.get('phone', '')) and
        is_field_valid(lead.get('website', '')) and
        is_field_valid(lead.get('email', ''))
    )


def normalize_lead(lead: dict) -> dict:
    """Normalize lead fields - replace empty with N/A for display."""
    return {
        "name": lead["name"] or "N/A",
        "address": lead["address"] or "N/A",
        "phone": lead["phone"] or "N/A",
        "website": lead["website"] or "N/A",
        "email": lead["email"] or "N/A",
        "opening_hours": lead["opening_hours"] or "N/A",
        "category": lead["category"],
        "city": lead["city"],
        "country": lead["country"],
    }


async def fetch_and_verify_leads(category: str, city: str, country: str, limit: int) -> List[dict]:
    """
    Main function: fetch from Overpass, scrape emails, return verified leads.
    Keeps searching until we hit limit or exhaust data.
    """
    tag_filter = get_tag_filter(category)

    # Geocode city
    bbox = await get_area_bbox(city, country)
    if not bbox:
        raise HTTPException(status_code=404, detail=f"Could not find location: {city}, {country}")

    # Fetch a large batch from Overpass
    fetch_limit = 500
    query = build_overpass_query(tag_filter, bbox, fetch_limit)

    # Try Overpass endpoints
    elements = []
    last_error = None
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            async with httpx.AsyncClient(timeout=90.0) as client:
                response = await client.post(endpoint, data={"data": query})
            if response.status_code == 200:
                data = response.json()
                elements = data.get("elements", [])
                break
            last_error = f"HTTP {response.status_code}"
        except Exception as e:
            last_error = str(e)
            continue

    if not elements and last_error:
        raise HTTPException(status_code=502, detail=f"Overpass API failed: {last_error}")

    # Extract raw leads, skip unnamed
    raw_leads = []
    seen_names = set()
    seen_phones = set()
    seen_emails = set()

    for el in elements:
        tags = el.get("tags", {})
        name = tags.get("name", "").strip().lower()
        if not name:
            continue

        # Extract and clean phone for dedup
        phone_raw = tags.get("phone", tags.get("contact:phone", tags.get("tel", "")))
        phone_digits = "".join(filter(str.isdigit, phone_raw))
        
        # Extract and clean email for dedup
        email = tags.get("email", tags.get("contact:email", "")).strip().lower()

        # Deduplication check: Name, Phone, or Email
        if name in seen_names:
            continue
        if phone_digits and phone_digits in seen_phones:
            continue
        if email and email in seen_emails:
            continue

        # Record as seen
        seen_names.add(name)
        if phone_digits:
            seen_phones.add(phone_digits)
        if email:
            seen_emails.add(email)

        raw_leads.append(extract_lead_raw(el, category, city, country))

    # Now scrape emails until we hit the exact limit
    verified = []
    
    # Process sequentially/in small chunks to stop as soon as we hit limit
    chunk_size = 5
    for i in range(0, len(raw_leads), chunk_size):
        if len(verified) >= limit:
            break
            
        chunk = raw_leads[i:i + chunk_size]
        
        async def process_lead(lead: dict) -> Optional[dict]:
            # If lead already has email from OSM, check if it's verified
            if is_verified_lead(lead):
                return normalize_lead(lead)
            
            # If lead has website but no email, try to scrape
            if (is_field_valid(lead.get('name', '')) and
                    is_field_valid(lead.get('address', '')) and
                    is_field_valid(lead.get('phone', '')) and
                    is_field_valid(lead.get('website', ''))):
                
                email = await scrape_email_from_website(lead['website'])
                if email:
                    email_lower = email.strip().lower()
                    # Final dedup check for scraped email
                    if email_lower in seen_emails:
                        return None
                    
                    lead['email'] = email
                    seen_emails.add(email_lower)
                    
            # Check again after scraping
            if is_verified_lead(lead):
                return normalize_lead(lead)
            return None

        chunk_results = await asyncio.gather(*[process_lead(lead) for lead in chunk])
        for result in chunk_results:
            if result:
                verified.append(result)
                if len(verified) >= limit:
                    break

    return verified[:limit]


# --- API Routes ---

@app.post("/search-leads")
async def search_leads(request: LeadRequest):
    global latest_search_results, latest_requested_limit
    try:
        leads = await fetch_and_verify_leads(
            request.category, request.city, request.country, request.limit
        )
        latest_search_results = leads
        latest_requested_limit = request.limit

        found = len(leads)
        requested = request.limit
        coverage_pct = round((found / requested) * 100) if requested > 0 else 0

        return {
            "status": "success",
            "count": found,
            "requested": requested,
            "coverage_percent": coverage_pct,
            "data": leads
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/download-excel")
async def download_excel(category: str = "leads", country: str = "results"):
    global latest_search_results
    if not latest_search_results:
        raise HTTPException(status_code=400, detail="No search results to download.")

    try:
        excel_data = []
        for lead in latest_search_results:
            excel_data.append({
                "Business Name": lead["name"],
                "Address": lead["address"],
                "Phone": lead["phone"],
                "Website": lead["website"],
                "Email": lead["email"],
                "Opening Hours": lead["opening_hours"],
                "Category": lead["category"],
                "City": lead["city"],
                "Country": lead["country"],
            })

        df = pd.DataFrame(excel_data)
        filename = f"leads_{category.lower()}_{country.lower()}.xlsx"
        file_path = os.path.join(BASE_DIR, filename)

        with pd.ExcelWriter(file_path, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Leads')
            workbook = writer.book
            worksheet = writer.sheets['Leads']
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter

            header_font = Font(bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")

            for col_num, value in enumerate(df.columns.values, 1):
                cell = worksheet.cell(row=1, column=col_num)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(horizontal="center")
                # Auto width
                max_len = max(
                    df[value].astype(str).map(len).max() if len(df) > 0 else 0,
                    len(value)
                ) + 4
                worksheet.column_dimensions[get_column_letter(col_num)].width = min(max_len, 50)

        return FileResponse(
            path=file_path,
            filename=filename,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/")
async def serve_frontend():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


app.mount("/", StaticFiles(directory=FRONTEND_DIR), name="frontend")

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)