import time
import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, StaleElementReferenceException, NoSuchElementException
from pathlib import Path
import datetime

COMPANY_SUFFIXES = [
    ', INC', ', LLC', ', LP', ', CORP',
    ' INC', ' LLC', ' LP', ' CORP',
    'L.P.', 'L.L.C.', ", INC.", " INC.",
    ', CORP.', ' CORP.'
]


def parse_owner_string(raw_string):
    parsed_owners = []
    if raw_string == "Not Found" or not raw_string:
        return [{'first_name': 'Not Found', 'last_name': 'Not Found'}]

    owner_parts = raw_string.split('&')
    last_name_memory = None

    for part in owner_parts:
        clean_part = part.strip()
        is_a_company = False
        processed_part = clean_part
        for suffix in COMPANY_SUFFIXES:
            if clean_part.upper().endswith(suffix):
                is_a_company = True
                suffix_start_index = clean_part.upper().rfind(suffix)
                processed_part = clean_part[:suffix_start_index].strip().rstrip(',')
                break
        name_bits = processed_part.split()
        if is_a_company:
            if len(name_bits) >= 2:
                last_name = name_bits[-1]
                first_name = " ".join(name_bits[:-1])
                parsed_owners.append({'first_name': first_name, 'last_name': last_name})
            elif len(name_bits) == 1:
                parsed_owners.append({'first_name': name_bits[0], 'last_name': ''})
        else:
            if len(name_bits) >= 2:
                last_name = name_bits[0]
                first_name = name_bits[1]
                last_name_memory = last_name
                parsed_owners.append({'first_name': first_name, 'last_name': last_name})
            elif len(name_bits) == 1 and last_name_memory:
                first_name = name_bits[0]
                parsed_owners.append({'first_name': first_name, 'last_name': last_name_memory})
            elif len(name_bits) == 1 and not last_name_memory:
                parsed_owners.append({'first_name': 'Unknown', 'last_name': name_bits[0]})
    return parsed_owners


def run_scraper():
    print("=" * 50)
    print(f"Starting new scraping run at: {datetime.datetime.now().strftime('%m-%d-%Y %H:%M:%S')}")
    print("=" * 50)

    date_added = datetime.datetime.now().strftime('%m/%d/%Y')

    chrome_options = Options()
    chrome_options.add_argument("--headless")
    chrome_options.add_argument("--window-size=1920,1080")
    driver = webdriver.Chrome(options=chrome_options)

    WEBSITE_URL = "https://apps2.collincountytx.gov/ForeclosureNotices"
    driver.get(WEBSITE_URL)

    scraped_properties = []

    try:
        WebDriverWait(driver, 30).until(EC.presence_of_element_located((By.CLASS_NAME, "mud-table-row")))
        time.sleep(3)

        print("--- Setting up filters and sorting ---")
        try:
            print("Applying 'Residential Single Family' filter...")
            property_types_label = WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.XPATH, "//label[text()='Property Types']")))
            driver.execute_script("arguments[0].click();", property_types_label)
            time.sleep(1)
            popover_panel_prop = WebDriverWait(driver, 10).until(
                EC.visibility_of_element_located((By.CLASS_NAME, "mud-popover-open")))
            residential_option = popover_panel_prop.find_element(By.XPATH,
                                                                 ".//div[contains(@class, 'mud-list-item') and .//p[starts-with(text(), 'Residential Single Family (A1)')]]")
            driver.execute_script("arguments[0].click();", residential_option)
            time.sleep(3)

            print("Sorting by 'Filed Date'...")
            sort_by_label = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.XPATH, "//label[text()='Sort By']")))
            driver.execute_script("arguments[0].click();", sort_by_label)
            time.sleep(1)
            popover_panel_sort = WebDriverWait(driver, 10).until(
                EC.visibility_of_element_located((By.CLASS_NAME, "mud-popover-open")))
            filed_date_option = popover_panel_sort.find_element(By.XPATH,
                                                                ".//div[contains(@class, 'mud-list-item') and .//p[text()='Filed Date']]")
            driver.execute_script("arguments[0].click();", filed_date_option)
            time.sleep(3)
            print("--- Setup complete ---")
        except Exception as e:
            print(f"Could not apply filters or sorting. The process failed. Error: {e}")

        page_number = 1
        while True:
            print(f"\n--- Processing Page {page_number} ---")
            rows = driver.find_elements(By.CLASS_NAME, "mud-table-row")
            num_listings_on_page = len(rows)
            print(f"Found {num_listings_on_page} listings on this page.")

            for i in range(num_listings_on_page):
                try:
                    original_window = driver.current_window_handle
                    current_row = driver.find_elements(By.CLASS_NAME, "mud-table-row")[i]
                    address_from_list = current_row.find_element(By.CLASS_NAME, "list-header").text.strip()
                    print(f"  ({i + 1}/{num_listings_on_page}) Processing: {address_from_list}")
                    sale_date = current_row.find_element(By.XPATH, ".//p[span[text()='Sale Date:']]").text.replace(
                        "Sale Date:", "").strip()
                    current_row.click()
                    WebDriverWait(driver, 10).until(EC.number_of_windows_to_be(2))
                    new_window = [window for window in driver.window_handles if window != original_window][0]
                    driver.switch_to.window(new_window)
                    try:
                        WebDriverWait(driver, 10).until(
                            EC.presence_of_element_located((By.XPATH, "//p[text()='Address']")))
                        address_element = driver.find_element(By.XPATH,
                                                              "//p[text()='Address']/parent::div/following-sibling::div[1]/p")
                        property_address_full = address_element.text.strip()
                        owner_element = driver.find_element(By.XPATH,
                                                            "//p[text()='Name']/parent::div/following-sibling::div[1]/p")
                        owner_name_raw = owner_element.text.strip()
                        street_address, city, state, zip_code = "Not Found", "Not Found", "Not Found", "Not Found"
                        if property_address_full != "Not Found":
                            try:
                                address_parts = property_address_full.split(',')
                                state_zip_part = address_parts[1].strip().split()
                                state = state_zip_part[0]
                                zip_code = state_zip_part[1]
                                street_and_city_part = address_parts[0].split()
                                city = street_and_city_part[-1]
                                street_address = " ".join(street_and_city_part[:-1])
                            except IndexError:
                                street_address = property_address_full
                        parsed_owners = parse_owner_string(owner_name_raw)
                        for owner in parsed_owners:
                            scraped_properties.append({
                                'Street Address': street_address, 'City': city, 'State': state, 'Zip Code': zip_code,
                                'First Name': owner['first_name'], 'Last Name': owner['last_name'],
                                'Sale Date': sale_date,
                                'Date Added': date_added
                            })
                    except Exception as e:
                        print(f"      -> ERROR: Could not find or parse data on detail page. Error: {e}")
                    driver.close()
                    driver.switch_to.window(original_window)
                    time.sleep(1)
                except Exception as e:
                    print(f"      -> An unexpected error occurred for a row. Skipping row. Error: {e}")
                    if len(driver.window_handles) > 1:
                        for handle in driver.window_handles:
                            if handle != original_window:
                                driver.switch_to.window(handle)
                                driver.close()
                        driver.switch_to.window(original_window)
                    continue
            try:
                next_page_button = driver.find_element(By.XPATH, "//button[@aria-label='Next page']")
                if not next_page_button.is_enabled():
                    print("\n--- Reached the last page. ---")
                    break
                else:
                    print("--- Clicking 'Next Page'... ---")
                    next_page_button.click()
                    page_number += 1
                    time.sleep(3)
            except NoSuchElementException:
                print("\n--- No more pages found. ---")
                break
    finally:
        print("\n--- Run finished. Processing results... ---")
        try:
            output_filename = "Collin_County_TX_Foreclosure_Notices.xlsx"
            if Path(output_filename).exists():
                print(f"Reading existing data from {output_filename}...")
                existing_df = pd.read_excel(output_filename)
                # Ensure date columns are treated as strings for comparison to avoid type errors
                existing_df['Sale Date'] = existing_df['Sale Date'].astype(str)
                if 'Date Added' in existing_df.columns:
                    existing_df['Date Added'] = existing_df['Date Added'].astype(str)
            else:
                print("No existing Excel file found. A new one will be created.")
                existing_df = pd.DataFrame()

            if scraped_properties:
                newly_scraped_df = pd.DataFrame(scraped_properties)
                if not existing_df.empty:
                    existing_addresses = set(existing_df['Street Address'])
                    new_rows_df = newly_scraped_df[~newly_scraped_df['Street Address'].isin(existing_addresses)]
                else:
                    new_rows_df = newly_scraped_df

                if not new_rows_df.empty:
                    print(f"Found {len(new_rows_df)} new properties to add.")
                    combined_df = pd.concat([existing_df, new_rows_df], ignore_index=True)
                    print("Updating and saving the Excel file...")
                    combined_df['Sale Date'] = pd.to_datetime(combined_df['Sale Date'], errors='coerce')
                    combined_df = combined_df.sort_values(by='Sale Date')
                    combined_df['Sale Date'] = combined_df['Sale Date'].dt.strftime('%m/%d/%Y')

                    column_order = ['First Name', 'Last Name', 'Street Address', 'City', 'State', 'Zip Code',
                                    'Sale Date', 'Date Added']
                    combined_df = combined_df[column_order]
                    combined_df.to_excel(output_filename, index=False)
                    print(f"Successfully updated '{output_filename}'.")
                else:
                    print("No new properties found. Excel file is already up-to-date.")
            else:
                print("No properties were scraped in this run. No changes made.")
        except Exception as e:
            print(f"Could not process or create Excel file. Error: {e}")
        if 'driver' in locals() and driver:
            driver.quit()


# Loop to run the program every hour
if __name__ == "__main__":
    while True:
        run_scraper()
        sleep_duration = 3600
        print(f"\n--- Run complete. Waiting for {int(sleep_duration / 60)} minutes before next run... ---")
        time.sleep(sleep_duration)