# main.py
import os
import time
import pandas as pd
from dotenv import load_dotenv
from utils.amap_attr import mapping_to_attributes
from utils.web_search_engine import search_and_store_brand_info

load_dotenv()

# ---------- USER CONFIGURATION ----------
category = "Tequila"  # Can be changed by user
input_file = "Iowa_data.xlsx"  # Input Excel file path
output_file = "product_attribute_mapping_new.xlsx"  # Output Excel file
use_web_search = True  # Enable web search for missing data
# ---------------------------------------

if not os.path.exists(input_file):
    raise FileNotFoundError(f"Input file not found: {input_file}")

df = pd.read_excel(input_file)

required_cols = ["Brand"]
for col in required_cols:
    if col not in df.columns:
        raise ValueError(f"Missing required column: {col}")

# Load or initialize output results
if os.path.exists(output_file):
    out_df = pd.read_excel(output_file)
    processed_brands = set(out_df["Brand"].astype(str).str.strip().tolist())
    print(f"✅ Found existing output file with {len(processed_brands)} processed brands. Resuming...")
else:
    out_df = pd.DataFrame(columns=[
        "Brand", "Aging Type", "Agave Purity", "ABV", "Barrel Type", 
        "Packaging", "Price Tier", "Region of Origin", "Flavor_L2", "Flavor_L3", 
        "Product Tier Type", "Evidence/Source"
    ])
    processed_brands = set()
    print("✅ No existing output file. Starting fresh.")

results = []
total = len(df)

for idx, row in df.iterrows():
    brand_name = str(row["Brand"]).strip()
    if brand_name in processed_brands:
        print(f"Skipping already processed: {brand_name} ({idx+1}/{total})")
        continue

    print(f"\n{'='*60}")
    print(f"Processing {brand_name} ({idx+1}/{total}) ...")
    print(f"{'='*60}")

    try:
        # Step 1: Search web for brand information (optional)
        web_context = ""
        if use_web_search:
            print(f"  🔍 Searching web for {brand_name}...")
            web_context = search_and_store_brand_info(brand_name=brand_name, category=category)
            if web_context:
                print(f"  ✅ Retrieved web context ({len(web_context)} chars)")
            else:
                print(f"  ⚠️  No web context found")

        # Step 2: Get attribute mapping (TWO-PASS)
        print(f"  🤖 Running TWO-PASS classification...")
        mapping = mapping_to_attributes(
            brand_name=brand_name,
            category=category,
            web_context=web_context
        )

        # mapping is a dict (guaranteed by map_attr)
        out_row = {
            "Brand": brand_name,
            "Aging Type": mapping.get("Aging Type", "N/A"),
            "Agave Purity": mapping.get("Agave Purity", "N/A"),
            "ABV": mapping.get("ABV", "N/A"),
            "Barrel Type": mapping.get("Barrel Type", "N/A"),
            "Packaging": mapping.get("Packaging", "N/A"),
            "Price Tier": mapping.get("Price Tier", "N/A"),
            "Region of Origin": mapping.get("Region of Origin", "N/A"),
            "Flavor_L2": mapping.get("Flavor_L2", "N/A"),
            "Flavor_L3": mapping.get("Flavor_L3", "N/A"),
            "Product Tier Type": mapping.get("Product Tier Type", "N/A"),
            "Evidence/Source": mapping.get("Evidence/Source", "No evidence found")
        }

        # Append to output DataFrame in memory AND save immediately to disk
        out_df = pd.concat([out_df, pd.DataFrame([out_row])], ignore_index=True)
        # Immediate save (ensures progress is persisted)
        out_df.to_excel(output_file, index=False)
        print(f"✅ Saved result for {brand_name}")
        print(f"   Aging: {out_row['Aging Type']} | ABV: {out_row['ABV']} | Price Tier: {out_row['Price Tier']}")
        print(f"   Flavor: {out_row['Flavor_L2']} - {out_row['Flavor_L3']} | Region: {out_row['Region of Origin']}")

        # gentle sleep to avoid tight looping and rate limiting
        time.sleep(4)

    except Exception as e:
        # On unexpected exceptions, still write a failure row with Evidence
        print(f"❌ Unexpected error for {brand_name}: {e}")
        fail_row = {
            "Brand": brand_name,
            "Aging Type": "N/A",
            "Agave Purity": "N/A",
            "ABV": "N/A",
            "Barrel Type": "N/A",
            "Packaging": "N/A",
            "Price Tier": "N/A",
            "Region of Origin": "N/A",
            "Flavor_L2": "N/A",
            "Flavor_L3": "N/A",
            "Product Tier Type": "N/A",
            "Evidence/Source": f"Exception: {str(e)}"
        }
        out_df = pd.concat([out_df, pd.DataFrame([fail_row])], ignore_index=True)
        out_df.to_excel(output_file, index=False)
        # continue to next brand
        continue

print("\n" + "="*60)
print("✅ Completed all brands (or skipped already processed).")
print(f"Final results saved to: {output_file}")
print("="*60)