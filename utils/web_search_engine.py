# utils/web_search_engine.py
import os
import json
import requests
from typing import Optional, List
from dotenv import load_dotenv

load_dotenv()

# Tavily API key
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")

if not TAVILY_API_KEY:
    print("⚠️  Warning: TAVILY_API_KEY not set. Web search will be disabled.")


def search_brand_info(brand_name: str, category: str = "Tequila") -> list:
    """
    Search Tavily API for brand information.
    Returns list of search results with 'title', 'content', 'url' keys.
    
    Optimized query to capture all attributes needed for classification.
    """
    if not TAVILY_API_KEY:
        print(f"⚠️  Skipping web search for {brand_name} (API key not configured)")
        return []

    # Enhanced query to capture all required attributes
    query = (
        f"{brand_name} tequila "
        f"ABV proof alcohol aging blanco reposado anejo extra anejo "
        f"flavor taste notes palate "
        f"barrel oak aged "
        f"price retail cost "
        f"region jalisco highlands lowlands "
        f"100% agave mixto "
        f"packaging bottle size"
    )
    
    url = "https://api.tavily.com/search"
    payload = {
        "api_key": TAVILY_API_KEY,
        "query": query,
        "include_answer": True,
        "max_results": 8,  # Increased to get more context
        "include_raw_content": True
    }

    try:
        response = requests.post(url, json=payload, timeout=15)
        response.raise_for_status()
        data = response.json()
        
        results = data.get("results", [])
        print(f"   Found {len(results)} search results for {brand_name}")
        return results
    except Exception as e:
        print(f"   ❌ Error searching Tavily: {e}")
        return []


def parse_and_chunk_content(results: list, brand_name: str, max_chars: int = 3000) -> str:
    """
    Parse search results and extract relevant information.
    Prioritizes official sources, retailer specs, and tequila databases.
    Returns concatenated, prioritized content.
    """
    if not results:
        return ""

    # Source priority (matching manager's framework)
    priority_rules = [
        # Priority 1: Brand Official Pages
        {"keywords": [brand_name.lower(), "official", "brand"], "score": 5},
        # Priority 2: Product Label / Label Info
        {"keywords": ["label", "image", "tasting notes"], "score": 4},
        # Priority 3: Retailers
        {"keywords": ["total wine", "master of malt", "liquor.com", "reserve bar", "drizly", "specs"], "score": 3},
        # Priority 4: Trusted Databases
        {"keywords": ["tequila", "database", "whiskey", "spirits", "distillery", "info"], "score": 2},
    ]
    
    chunks = []
    
    for result in results:
        title = result.get("title", "").strip()
        content = result.get("content", "").strip()
        url = result.get("url", "").strip()
        
        if not content:
            continue
        
        # Calculate priority score
        priority_score = 0
        url_lower = url.lower()
        title_lower = title.lower()
        content_lower = content.lower()
        
        for rule in priority_rules:
            if any(kw in url_lower or kw in title_lower for kw in rule["keywords"]):
                priority_score = max(priority_score, rule["score"])
        
        # Check if content contains relevant attribute keywords
        relevant_keywords = [
            # Aging
            "blanco", "joven", "reposado", "anejo", "extra anejo", "cristalino", "aging", "aged",
            # ABV
            "abv", "proof", "alcohol by volume", "alcohol content",
            # Agave
            "100% agave", "mixto", "agave purity",
            # Flavor
            "flavor", "flavour", "taste", "notes", "palate", "citrus", "vanilla", "caramel", 
            "coconut", "coffee", "oak", "spiced", "herbal", "smoke", "fruity", "sweet",
            # Barrel
            "barrel", "oak", "american oak", "french oak", "bourbon", "whiskey", "sherry", 
            "wine", "cognac", "rum", "port", "charred",
            # Price
            "price", "cost", "msrp", "retail", "usd", "$",
            # Region
            "jalisco", "highlands", "lowlands", "region", "origin", "mexico", "tequila",
            # Packaging
            "bottle", "ml", "size", "packaging", "gift", "pack"
        ]
        
        is_relevant = any(kw in content_lower for kw in relevant_keywords)
        
        if is_relevant or priority_score > 0:
            chunk = f"Title: {title}\nURL: {url}\nContent: {content}\n---\n"
            chunks.append((priority_score, chunk))
    
    # Sort by priority (higher first) and concatenate
    chunks.sort(key=lambda x: x[0], reverse=True)
    concatenated = "".join([chunk for _, chunk in chunks])
    
    # Truncate to max_chars to avoid exceeding token limits
    return concatenated[:max_chars] if concatenated else ""


def search_and_store_brand_info(brand_name: str, category: str = "Tequila") -> str:
    """
    Main function: Search web for brand, parse, and return context string.
    This context is passed to PASS 1 of the LLM for fact extraction.
    """
    results = search_brand_info(brand_name=brand_name, category=category)
    
    if not results:
        return ""
    
    context = parse_and_chunk_content(results, brand_name)
    return context


def extract_specific_field(content: str, field_name: str) -> Optional[str]:
    """
    Helper: Extract a specific field from search content.
    E.g., extract_specific_field(content, "ABV") -> "40%"
    
    This is useful for high-confidence extractions before LLM processing.
    """
    lines = content.lower().split("\n")
    field_lower = field_name.lower()
    
    for line in lines:
        if field_lower in line:
            # Simple extraction: look for numbers after colon
            if ":" in line:
                parts = line.split(":")
                if len(parts) > 1:
                    return parts[-1].strip()
    
    return None