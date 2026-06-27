# utils/amap_attr.py

import os
import re
import json
import time
import itertools
from typing import Optional, Dict
from dotenv import load_dotenv

# Flexible JSON parser
try:
    import json5
except Exception:
    json5 = None

# CORRECT client for Groq LLM
from groq import Groq

load_dotenv()

# Load GROQ keys rotation
raw_keys = os.getenv("GROQ_KEYS", "")
API_KEYS = [k.strip() for k in raw_keys.split(",") if k.strip()]

if not API_KEYS:
    raise ValueError("GROQ_KEYS env variable missing or empty")

KEY_CYCLE = itertools.cycle(API_KEYS)

MODEL_NAME = "llama-3.3-70b-versatile"

# ==================== ATTRIBUTE DEFINITIONS ====================

AGING_TYPES = ["Blanco", "Joven", "Reposado", "Anejo", "ExtraAnejo", "Cristalino", "N/A"]

AGAVE_PURITY = ["100Agave", "Mixto", "N/A"]

ABV_LEVELS = {
    "Low (35-38)": ["Low", "35", "36", "37", "38"],
    "Standard (40)": ["Standard", "40", "80 proof"],
    "High (42+)": ["High", "42", "43", "44", "45", "46", "50", "51", "52", "120 proof", "130 proof"]
}

BARREL_TYPES = [
    "AmericanOak", "FrenchOak", "BourbonBarrel", "WhiskyBarrel", 
    "SherryCask", "WineCask", "CognacCask", "RumCask", "PortCask", 
    "CharredOak", "NewOak", "UsedOak", "N/A"
]

PACKAGING = ["Bottle", "Mini", "GiftPack", "Handcrafted", "LimitedEdition", "N/A"]

REGION_MAPPING = {
    "highlands": "Jalisco Highlands",
    "los altos": "Jalisco Highlands",
    "valley": "Jalisco Lowlands",
    "tequila": "Jalisco Lowlands",
    "lowlands": "Jalisco Lowlands",
}

FLAVOR_HIERARCHY = {
    "Classic": ["Classic"],
    "Citrus": ["Lime", "Lemon", "Orange", "Grapefruit", "BloodOrange"],
    "Fruity": ["Mango", "Pineapple", "Watermelon", "Strawberry", "Peach", "Guava"],
    "Sweet & Creamy": ["Vanilla", "Coconut", "Caramel", "Chocolate", "Coffee", "Almond"],
    "Spiced & Warm": ["Cinnamon", "Clove", "Ginger", "Chili", "BlackPepper", "Honey", "Agave"],
    "Herbal & Smoky": ["Mint", "Basil", "Lemongrass", "Lavender", "Smoke", "OakSmoke"]
}

PRICE_TIER_MAPPING = {
    "Value": (0, 25),
    "Mainstream": (25, 40),
    "Premium": (40, 70),
    "SuperPremium": (70, 120),
    "UltraPremium": (120, float('inf'))
}



# ==================== SYSTEM PROMPTS ====================

PASS1_SYSTEM_PROMPT = """
You are an expert Tequila product analyst performing FACT EXTRACTION ONLY.

CRITICAL RULES FOR PASS 1:
1. Extract ONLY facts EXPLICITLY stated in the provided sources
2. Do NOT guess, infer, or assume anything
3. If a fact is not explicitly mentioned -> output "N/A"
4. Use ONLY the source priority order:
   - Priority 1: Brand Website / Official Product Page
   - Priority 2: Product Label Image
   - Priority 3: Retailer Site (TotalWine, Master of Malt, Liquor.com, etc.)
   - Priority 4: Trusted Tequila Database
   - Priority 5: Otherwise N/A

EXTRACT EXACTLY these attributes (or N/A):
- Aging Type: Blanco, Joven, Reposado, Anejo, ExtraAnejo, Cristalino
- Agave Purity: 100Agave, Mixto
- ABV: Low (35-38), Standard (40), High (42+) [convert proof to ABV if needed: ABV = Proof/2]
- Barrel Type: AmericanOak, FrenchOak, BourbonBarrel, WhiskyBarrel, SherryCask, WineCask, CognacCask, RumCask, PortCask, CharredOak, NewOak, UsedOak
- Packaging: Bottle, Mini, GiftPack, Handcrafted, LimitedEdition
- Price: Exact retail price in USD (e.g., "$89.99") or N/A
- Region: Raw region text from label (e.g., "Jalisco", "Los Altos", "Highlands", "Tequila Valley", etc.) or N/A
- Flavour: List ALL flavors mentioned (comma-separated, e.g., "vanilla, citrus,fruity, oak") or N/A

For EVIDENCE: Include the exact snippet from source and source URL/type for each extracted value.

You MUST ensure the JSON is complete, valid, and not truncated.
If a value looks long, shorten it — but do NOT cut it mid-word.
If uncertain, return a shorter valid string.
NEVER cut JSON output halfway.

OUTPUT: Return ONLY a valid JSON object with these keys:
{
  "Aging Type": "ExtraAnejo or N/A",
  "Agave Purity": "100Agave or N/A",
  "ABV": "High (42+) or N/A",
  "Barrel Type": "AmericanOak or N/A",
  "Packaging": "Bottle or N/A",
  "Price": "$89.99 or N/A",
  "Region": "Los Altos or N/A",
  "Flavour": "vanilla, citrus, oak , fruity or N/A",
  "Evidence": "Source type | URL | 'snippet'"
}
""".strip()

PASS2_SYSTEM_PROMPT = """
You are an expert Tequila product analyst performing LOGIC APPLICATION ONLY.

CRITICAL RULES FOR PASS 2:
1. Use ONLY the extracted values from PASS 1 (do not introduce new information)
2. Apply the locked business logic rules below
3. If PASS 1 value is "N/A" -> output "N/A"

BUSINESS LOGIC RULES:

1. PRICE TIER (map from Price in USD):
   - Value: < $25
   - Mainstream: $25-$40
   - Premium: $40-$70
   - SuperPremium: $70-$120
   - UltraPremium: > $120

2. FLAVOR_L2 (map flavours to categories):
   - Classic: if only "Classic"
   - Citrus: if flavours contain lime, lemon, orange, grapefruit, blood orange
   - Fruity: if flavours contain mango, pineapple, watermelon, strawberry, peach, guava
   - Sweet & Creamy: if flavours contain vanilla, coconut, caramel, chocolate, coffee, almond
   - Spiced & Warm: if flavours contain cinnamon, clove, ginger, chili, pepper, honey, agave
   - Herbal & Smoky: if flavours contain mint, basil, lemongrass, lavender, smoke, oak, smoke
   - N/A: if no flavours provided

3. FLAVOR_L3 (pick most prominent specific flavor from PASS 1):
   - Use the MOST REPEATED or MOST PROMOTED flavor in the source
   - Map to exact L3 values:
     * Citrus: Lime, Lemon, Orange, Grapefruit, BloodOrange
     * Fruity: Mango, Pineapple, Watermelon, Strawberry, Peach, Guava
     * Sweet & Creamy: Vanilla, Coconut, Caramel, Chocolate, Coffee, Almond
     * Spiced & Warm: Cinnamon, Clove, Ginger, Chili, BlackPepper, Honey, Agave
     * Herbal & Smoky: Mint, Basil, Lemongrass, Lavender, Smoke, OakSmoke
     * Classic: Classic
   - If multiple flavors in category, pick FIRST MENTIONED or MOST EXPLICIT
   - If ambiguous, pick N/A

4. REGION OF ORIGIN (map from Region in PASS 1):
   - If "Los Altos" or "Highlands" or "Highland" -> "Jalisco Highlands"
   - If "Valley" or "Tequila" or "Lowland" or "Tequila Valley" -> "Jalisco Lowlands"
   - If other explicit region mentioned -> "Other Regions"
   - If N/A -> "N/A"


OUTPUT: Return ONLY a valid JSON object with these keys:
{
  "Price Tier": 
  "Flavor_L2":
  "Flavor_L3": 
  "Region of Origin":
}
""".strip()

# ==================== HELPER FUNCTIONS ====================

def _get_next_key():
    return next(KEY_CYCLE)


def clean_model_output(raw: str) -> str:
    """
    Robustly extracts the first JSON object from model output.
    Handles code fences, extra text, and nested braces.
    """
    if raw is None:
        return ""

    text = raw.strip()

    # Remove any ``` or ```json fences
    text = re.sub(r"```json", "", text, flags=re.IGNORECASE)
    text = text.replace("```", "").strip()

    # Extract first JSON-like block
    match = re.search(r"\{(?:[^{}]|(?:\{[^{}]*\}))*\}", text, flags=re.DOTALL)
    if match:
        return match.group(0).strip()

    return text



def parse_json_flexibly(text: str):
    if not text:
        return None

    try:
        return json.loads(text)
    except Exception:
        pass

    if json5:
        try:
            return json5.loads(text)
        except Exception:
            pass

    return None


def normalize_value(key: str, value: str) -> str:
    """Normalize extracted values to match allowed values exactly."""
    if not value or value == "N/A":
        return "N/A"
    
    value = value.strip()
    
    # Normalize Aging Type
    if key == "Aging Type":
        for allowed in AGING_TYPES:
            if allowed.lower() in value.lower():
                return allowed
    
    # Normalize Agave Purity
    if key == "Agave Purity":
        if "100" in value and "agave" in value.lower():
            return "100Agave"
        if "mixto" in value.lower():
            return "Mixto"
    
    # Normalize ABV
    if key == "ABV":
        if any(x in value for x in ["35", "36", "37", "38"]):
            return "Low (35-38)"
        if "40" in value or "80 proof" in value.lower():
            return "Standard (40)"
        if any(x in value for x in ["42", "43", "44", "45", "46", "50", "120 proof", "130 proof"]):
            return "High (42+)"
    
    # Normalize Barrel Type
    if key == "Barrel Type":
        for allowed in BARREL_TYPES:
            if allowed.lower() in value.lower().replace(" ", "").replace("-", ""):
                return allowed
    
    # Normalize Packaging
    if key == "Packaging":
        for allowed in PACKAGING:
            if allowed.lower() in value.lower():
                return allowed
    
    return value


def extract_price_from_string(price_str: str) -> Optional[float]:
    """Extract numeric price from string like '$89.99'."""
    if not price_str or price_str == "N/A":
        return None
    
    # Find all numbers and decimals
    match = re.search(r'\$?(\d+(?:\.\d{2})?)', price_str)
    if match:
        try:
            return float(match.group(1))
        except:
            pass
    
    return None


def get_price_tier(price: str) -> str:
    """Map price to tier."""
    if not price or price == "N/A":
        return "N/A"
    
    price_float = extract_price_from_string(price)
    if price_float is None:
        return "N/A"
    
    for tier, (min_p, max_p) in PRICE_TIER_MAPPING.items():
        if min_p <= price_float < max_p:
            return tier
    
    return "N/A"


def get_flavor_l2(flavour_str: str) -> str:
    """Map flavor string to L2 category."""
    if not flavour_str or flavour_str == "N/A":
        return "N/A"
    
    flavour_lower = flavour_str.lower()
    
    # Check each category
    for category, flavors in FLAVOR_HIERARCHY.items():
        for flavor in flavors:
            if flavor.lower() in flavour_lower:
                return category
    
    return "N/A"


def get_flavor_l3(flavour_str: str, flavor_l2: str) -> str:
    """Extract most prominent L3 flavor from L2 category."""
    if not flavour_str or flavour_str == "N/A" or not flavor_l2 or flavor_l2 == "N/A":
        return "N/A"
    
    flavour_lower = flavour_str.lower()
    
    # Get allowed L3 values for this L2 category
    if flavor_l2 not in FLAVOR_HIERARCHY:
        return "N/A"
    
    allowed_l3 = FLAVOR_HIERARCHY[flavor_l2]
    
    # Find which L3 appears in the flavor string (first match wins)
    for l3 in allowed_l3:
        if l3.lower() in flavour_lower:
            return l3
    
    return "N/A"


def get_region_of_origin(region_str: str) -> str:
    """Map region to origin category."""
    if not region_str or region_str == "N/A":
        return "N/A"
    
    region_lower = region_str.lower()
    
    # Check mapping
    for keyword, mapped_region in REGION_MAPPING.items():
        if keyword in region_lower:
            return mapped_region
    
    # If some other region is mentioned, mark as Other Regions
    if region_lower.strip():
        return "Other Regions"
    
    return "N/A"



# ==================== PASS FUNCTIONS ====================

def pass1_fact_extraction(
    brand_name: str,
    web_context: str,
    max_retries: int = 2,
    backoff_base: float = 1.0
) -> dict:
    """
    PASS 1: Extract facts ONLY from web context.
    Returns dict with raw extracted values and evidence.
    """
    
    context_block = f"Web Search Information:\n{web_context}\n---\n" if web_context else ""

    user_prompt = f"""
{context_block}
Brand Name: {brand_name}
Category: Tequila

Perform FACT EXTRACTION ONLY. Extract each attribute or mark as N/A.
Return ONLY valid JSON (no other text).
""".strip()

    attempt = 0
    last_error = ""

    while attempt <= max_retries:
        try:
            api_key = _get_next_key()
            client = Groq(api_key=api_key)

            response = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": PASS1_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.1,
                max_tokens=1000
            )

            raw = response.choices[0].message.content
            cleaned = clean_model_output(raw)
            parsed = parse_json_flexibly(cleaned)

            if parsed and isinstance(parsed, dict):
                # Ensure all keys exist
                required = [
                    "Aging Type", "Agave Purity", "ABV", "Barrel Type",
                    "Packaging", "Price", "Region", "Flavour", "Evidence"
                ]
                for key in required:
                    if key not in parsed:
                        parsed[key] = "N/A"
                
                return parsed

            last_error = f"Invalid JSON from model: {raw[:200]}"
            attempt += 1

            if attempt <= max_retries:
                time.sleep(backoff_base * (2 ** (attempt - 1)))

        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
            attempt += 1
            if attempt <= max_retries:
                time.sleep(backoff_base * (2 ** (attempt - 1)))

    # Fallback
    return {
        "Aging Type": "N/A",
        "Agave Purity": "N/A",
        "ABV": "N/A",
        "Barrel Type": "N/A",
        "Packaging": "N/A",
        "Price": "N/A",
        "Region": "N/A",
        "Flavour": "N/A",
        "Evidence": f"PASS1 Error: {last_error}"
    }


def pass2_logic_application(pass1_result: dict) -> dict:
    """
    PASS 2: Apply business logic to derive final values.
    Uses ONLY data from PASS 1.
    """
    
    try:
        # Normalize PASS 1 values
        aging_type = normalize_value("Aging Type", pass1_result.get("Aging Type", "N/A"))
        agave_purity = normalize_value("Agave Purity", pass1_result.get("Agave Purity", "N/A"))
        abv = normalize_value("ABV", pass1_result.get("ABV", "N/A"))
        barrel_type = normalize_value("Barrel Type", pass1_result.get("Barrel Type", "N/A"))
        packaging = normalize_value("Packaging", pass1_result.get("Packaging", "N/A"))
        price = pass1_result.get("Price", "N/A")
        region = pass1_result.get("Region", "N/A")
        flavour = pass1_result.get("Flavour", "N/A")
        evidence = pass1_result.get("Evidence", "No evidence found")
        
        # Apply business logic
        price_tier = get_price_tier(price)
        flavor_l2 = get_flavor_l2(flavour)
        flavor_l3 = get_flavor_l3(flavour, flavor_l2)
        region_of_origin = get_region_of_origin(region)
        
        return {
            "Aging Type": aging_type,
            "Agave Purity": agave_purity,
            "ABV": abv,
            "Barrel Type": barrel_type,
            "Packaging": packaging,
            "Price Tier": price_tier,
            "Region of Origin": region_of_origin,
            "Flavor_L2": flavor_l2,
            "Flavor_L3": flavor_l3,
            "Evidence/Source": evidence
        }
    
    except Exception as e:
        return {
            "Aging Type": "N/A",
            "Agave Purity": "N/A",
            "ABV": "N/A",
            "Barrel Type": "N/A",
            "Packaging": "N/A",
            "Price Tier": "N/A",
            "Region of Origin": "N/A",
            "Flavor_L2": "N/A",
            "Flavor_L3": "N/A",
            "Evidence/Source": f"PASS2 Error: {str(e)}"
        }


# ==================== MAIN FUNCTION ====================

def mapping_to_attributes(
    brand_name: str,
    category: str,
    web_context: str = ""
) -> dict:
    """
    Main function: Execute TWO-PASS pipeline.
    PASS 1: Extract facts from web context
    PASS 2: Apply business logic to derive final attributes
    """
    
    # PASS 1: Fact Extraction
    pass1_result = pass1_fact_extraction(
        brand_name=brand_name,
        web_context=web_context
    )
    
    # PASS 2: Logic Application
    pass2_result = pass2_logic_application(pass1_result)
    
    return pass2_result