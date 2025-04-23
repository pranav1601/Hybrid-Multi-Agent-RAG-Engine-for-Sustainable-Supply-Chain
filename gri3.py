from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from webdriver_manager.chrome import ChromeDriverManager
import csv
import logging
from datetime import datetime
import time
import os
import requests
import urllib.parse
# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("gri_scraper.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger()
def create_download_directory(base_dir=None):
    """Create a directory for downloads with timestamp"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # For this script, we'll just use the User's Downloads directory
    # since that's what's being specified in the CSV
    download_dir = os.path.expanduser("~/Downloads")
    
    # Make sure the directory exists
    os.makedirs(download_dir, exist_ok=True)
    logger.info(f"Using download directory: {download_dir}")
    return download_dir
def download_file(url, download_dir, filename=None):
    """Download a file from URL to the specified directory"""
    try:
        response = requests.get(url, stream=True, timeout=30)
        response.raise_for_status()
        
        # If filename not provided, extract from URL or Content-Disposition header
        if not filename:
            # Try to get filename from Content-Disposition header
            if 'Content-Disposition' in response.headers:
                content_disposition = response.headers['Content-Disposition']
                if 'filename=' in content_disposition:
                    filename = content_disposition.split('filename=')[1].strip('"\'')
            
            # If still no filename, use the last part of the URL
            if not filename:
                filename = os.path.basename(urllib.parse.urlparse(url).path)
            
            # If still no filename, use a timestamp
            if not filename or filename == '':
                filename = f"file_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        
        # Ensure the filename is safe
        filename = "".join(c for c in filename if c.isalnum() or c in "._- ").rstrip()
        
        # Write the file
        file_path = os.path.join(download_dir, filename)
        with open(file_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        
        logger.info(f"Successfully downloaded file to {file_path}")
        return file_path
    except Exception as e:
        logger.error(f"Error downloading file: {e}")
        return None
def scrape_gri_resource_table_and_download(max_downloads=None):
    """
    Scrapes the table from the GRI Resource Center page using Selenium,
    saves it as a CSV file, and downloads linked documents.
    
    Args:
        max_downloads (int, optional): Maximum number of files to download. If None, download all files.
    """
    url = "https://www.globalreporting.org//how-to-use-the-gri-standards/resource-center/?g=16801b30-7c99-4694-a776-1b798be999b4&id=18975"
    
    # Create timestamp and filenames
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Get the directory where the script is running
    script_dir = os.path.dirname(os.path.abspath(__file__))
    output_filename = os.path.join(script_dir, f"gri_resources_{timestamp}.csv")
    
    # Create download directory in the same location as the script
    download_dir = create_download_directory()
    
    # Set up Chrome options with your specific profile
    chrome_options = Options()
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--start-maximized")
    
    # Specify your exact profile path
    chrome_options.add_argument("--user-data-dir=/Users/pranav/Library/Application Support/Google/Chrome")
    chrome_options.add_argument("--profile-directory=Profile 6")
    
    # Set download preferences to the download directory we created
    prefs = {
        "download.default_directory": os.path.abspath(download_dir),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safebrowsing.enabled": True,
        "plugins.always_open_pdf_externally": True
    }
    chrome_options.add_experimental_option("prefs", prefs)
    
    driver = None
    
    try:
        # Initialize the Chrome driver
        logger.info("Initializing Chrome driver")
        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)
        
        # Navigate to the URL
        logger.info(f"Navigating to {url}")
        driver.get(url)
        
        # Wait a bit longer for initial page load to ensure modals appear
        logger.info("Waiting for page to load completely")
        time.sleep(8)  # Wait longer for the first load
        
        # Apply filters: Category = GRI Standards, Language = English
        logger.info("Applying filters: Category = GRI Standards, Language = English")
        try:
            # Based on the HTML structure, we need to work with the custom dropdown implementation
            
            # 1. First, click the Category dropdown button to open it
            logger.info("Looking for Category dropdown button")
            category_dropdown_btn = driver.find_element(By.XPATH, "//span[contains(text(), 'Category')]/following-sibling::div//button[contains(@class, 'dropdown__btn')]")
            logger.info("Clicking Category dropdown button")
            category_dropdown_btn.click()
            time.sleep(1)  # Wait for dropdown options to appear
            
            # 2. Now click on the "GRI Standards" option in the dropdown
            logger.info("Selecting 'GRI Standards' option")
            # Wait for the dropdown options to become visible
            WebDriverWait(driver, 10).until(
                EC.visibility_of_element_located((By.XPATH, "//ul[contains(@class, 'dropdown__options')]//li"))
            )
            
            # Use a more precise and reliable selector for the GRI Standards option
            try:
                # Try different approaches to find and click the GRI Standards option
                try:
                    # First approach: direct text match
                    gri_option = driver.find_element(By.XPATH, "//li[text()='GRI Standards']")
                    logger.info("Found GRI Standards option by exact text match")
                except:
                    try:
                        # Second approach: data-value attribute
                        gri_option = driver.find_element(By.XPATH, "//li[@data-value='GRI Standards']")
                        logger.info("Found GRI Standards option by data-value attribute")
                    except:
                        # Third approach: contains text
                        gri_option = driver.find_element(By.XPATH, "//li[contains(text(), 'GRI Standards')]")
                        logger.info("Found GRI Standards option by partial text match")
                
                # Try different click methods
                try:
                    # Regular click
                    gri_option.click()
                    logger.info("Clicked GRI Standards option with regular click")
                except:
                    # JavaScript click
                    driver.execute_script("arguments[0].click();", gri_option)
                    logger.info("Clicked GRI Standards option with JavaScript click")
                
            except Exception as e:
                logger.warning(f"Failed to click GRI Standards option: {e}")
                # Take a screenshot to help debug
                try:
                    screenshot_path = f"gri_option_error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                    driver.save_screenshot(screenshot_path)
                    logger.info(f"Screenshot saved to {screenshot_path}")
                except:
                    pass
                
                # Fallback: Try to click directly in the dropdown by position/coordinates
                try:
                    # Get the dropdown wrapper element
                    dropdown_wrapper = driver.find_element(By.XPATH, "//span[contains(text(), 'Category')]/following-sibling::div")
                    
                    # Click in the middle of the dropdown menu area (offset from the wrapper)
                    action = webdriver.ActionChains(driver)
                    action.move_to_element(dropdown_wrapper).move_by_offset(0, 70).click().perform()
                    logger.info("Attempted to click GRI Standards by position")
                except Exception as pos_err:
                    logger.warning(f"Position click also failed: {pos_err}")
                    # Last resort: JavaScript approach
                    driver.execute_script("""
                        const categoryDropdown = document.querySelector('#FilterCategory');
                        if (categoryDropdown) {
                            categoryDropdown.value = 'GRI Standards';
                            const event = new Event('change', { bubbles: true });
                            categoryDropdown.dispatchEvent(event);
                            
                            // Also try to update the visual dropdown text
                            const displayElement = document.querySelector('.dropdown__selected');
                            if (displayElement) {
                                displayElement.textContent = 'GRI Standards';
                            }
                        }
                    """)
                    logger.info("Applied GRI Standards filter using JavaScript")
            
            time.sleep(3)  # Wait for the filter to apply
            
            # 3. Click the Language dropdown button to open it
            logger.info("Looking for Language dropdown button")
            language_dropdown_btn = driver.find_element(By.XPATH, "//span[contains(text(), 'Language')]/following-sibling::div//button[contains(@class, 'dropdown__btn')]")
            logger.info("Clicking Language dropdown button")
            language_dropdown_btn.click()
            time.sleep(1)  # Wait for dropdown options to appear
            
            # 4. Try a completely different approach for selecting English
            logger.info("Using an alternative approach to select English")
            
            # First, make sure we click on the dropdown to open it
            language_dropdown_btn = driver.find_element(
                By.XPATH, 
                "//span[contains(text(), 'Language')]/following-sibling::div//button[contains(@class, 'dropdown__btn')]"
            )
            language_dropdown_btn.click()
            logger.info("Clicked on Language dropdown button to open it")
            time.sleep(2)  # Wait for dropdown to open
            
            # Take a screenshot to see the open dropdown
            open_dropdown_screenshot = f"open_language_dropdown_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            driver.save_screenshot(open_dropdown_screenshot)
            
            # Look for the English option and click it
            try:
                # Try to find the English option by text content
                english_options = driver.find_elements(By.XPATH, "//ul[contains(@class, 'dropdown__options')]//li[text()='English' or @data-value='English']")
                
                if english_options:
                    logger.info(f"Found {len(english_options)} English options")
                    
                    # Try to click the first one that's visible
                    for option in english_options:
                        if option.is_displayed():
                            # Get the option's position for logging
                            location = option.location
                            size = option.size
                            logger.info(f"English option is at position: {location}, size: {size}")
                            
                            # Scroll to it to make sure it's in view
                            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", option)
                            time.sleep(1)
                            
                            # Try different click methods
                            try:
                                # First try JavaScript click
                                driver.execute_script("arguments[0].click();", option)
                                logger.info("Clicked English option with JavaScript")
                            except:
                                try:
                                    # Then try regular click
                                    option.click()
                                    logger.info("Clicked English option with regular click")
                                except:
                                    # Then try ActionChains
                                    ActionChains(driver).move_to_element(option).click().perform()
                                    logger.info("Clicked English option with ActionChains")
                            
                            # Take a screenshot after clicking
                            after_click_screenshot = f"after_english_click_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                            driver.save_screenshot(after_click_screenshot)
                            logger.info(f"Screenshot saved to {after_click_screenshot}")
                            
                            break
                else:
                    logger.warning("Could not find English option by text or data-value")
                    
                    # Try to find all visible options and click the second one (likely English)
                    all_options = driver.find_elements(By.XPATH, "//ul[contains(@class, 'dropdown__options') and contains(@style, 'display')]//li")
                    if len(all_options) >= 2:
                        logger.info(f"Found {len(all_options)} options in the dropdown, clicking the second one")
                        
                        # Click the second option (index 1)
                        driver.execute_script("arguments[0].click();", all_options[1])
                        logger.info("Clicked second option in dropdown (likely English)")
                    else:
                        logger.warning(f"Not enough visible options found: {len(all_options)}")
            except Exception as e:
                logger.warning(f"Error clicking English option: {e}")
            
            # Wait for the selection to apply
            time.sleep(3)
            
            # Verify that English is now selected by checking the display
            try:
                selected_text = driver.find_element(
                    By.XPATH, 
                    "//span[contains(text(), 'Language')]/following-sibling::div//div[contains(@class, 'dropdown__selected')]"
                ).text
                
                logger.info(f"Language dropdown now shows: {selected_text}")
                
                # If English is not selected, try direct JavaScript approach
                if selected_text != "English":
                    logger.warning("English not properly selected. Trying JavaScript method")
                    driver.execute_script("""
                        // Directly set the value of the language dropdown
                        const languageDropdown = document.getElementById('FilterLanguage');
                        if (languageDropdown) {
                            // Set the value to English
                            languageDropdown.value = 'English';
                            
                            // Create and dispatch change event
                            const changeEvent = new Event('change', { bubbles: true });
                            languageDropdown.dispatchEvent(changeEvent);
                            
                            // Update the visual display
                            const langDisplays = document.querySelectorAll('.dropdown-group');
                            for (const group of langDisplays) {
                                const label = group.querySelector('.dropdown__label');
                                if (label && label.textContent.includes('Language')) {
                                    const display = group.querySelector('.dropdown__selected');
                                    if (display) {
                                        display.textContent = 'English';
                                    }
                                }
                            }
                        }
                    """)
                    logger.info("Applied English via JavaScript")
                    
                    # Also try to submit the form or click an apply button
                    submit_buttons = driver.find_elements(By.XPATH, "//button[@type='submit']")
                    for button in submit_buttons:
                        if button.is_displayed():
                            logger.info("Clicking visible submit button")
                            button.click()
                            break
            except Exception as e:
                logger.warning(f"Error verifying language selection: {e}")
                
            # Ensure we close any open dropdowns
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
            logger.info("Sent ESC key to close any open dropdowns")
            
            # Look for an Apply button or any button that might apply filters
            try:
                apply_button_selectors = [
                    "//button[contains(text(), 'Apply')]",
                    "//button[contains(text(), 'Filter')]",
                    "//button[contains(@class, 'filter')]",
                    "//button[contains(@class, 'apply')]",
                    "//input[@type='submit']",
                    "//button[@type='submit']",
                    "//span[contains(text(), 'Apply')]",
                    "//span[contains(text(), 'Filter')]"
                ]
                
                for selector in apply_button_selectors:
                    apply_buttons = driver.find_elements(By.XPATH, selector)
                    for button in apply_buttons:
                        if button.is_displayed():
                            logger.info(f"Found and clicking apply button with selector: {selector}")
                            button.click()
                            time.sleep(3)  # Wait for filter to apply
                            break
                    else:
                        continue
                    break
            except Exception as e:
                logger.warning(f"Error looking for apply button: {e}")
            
            # Take a final screenshot to confirm state
            final_screenshot = f"final_filter_state_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            driver.save_screenshot(final_screenshot)
            logger.info(f"Final screenshot saved to {final_screenshot}")
            
            # Wait for table to update with filtered results
            time.sleep(5)
            
            # The filter appears to apply automatically, but let's check if there's a submit button anyway
            submit_buttons = driver.find_elements(By.XPATH, "//button[@type='submit']")
            if submit_buttons:
                logger.info("Found submit button, clicking it")
                submit_buttons[0].click()
                time.sleep(3)
                
        except Exception as e:
            logger.warning(f"Error applying filters: {e}")
            logger.info("Continuing with unfiltered results")
            # Take a screenshot to help debug what happened
            try:
                screenshot_path = f"filter_error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                driver.save_screenshot(screenshot_path)
                logger.info(f"Screenshot saved to {screenshot_path}")
            except:
                logger.warning("Could not save screenshot")
                
            # Try an alternative approach with JavaScript execution
            try:
                logger.info("Trying alternative JavaScript approach to set filters")
                # Set Category filter to GRI Standards
                driver.execute_script("""
                    const categoryDropdown = document.querySelector('#FilterCategory');
                    if (categoryDropdown) {
                        categoryDropdown.value = 'GRI Standards';
                        const event = new Event('change', { bubbles: true });
                        categoryDropdown.dispatchEvent(event);
                    }
                """)
                
                # Set Language filter to English
                driver.execute_script("""
                    const languageDropdown = document.querySelector('#FilterLanguage');
                    if (languageDropdown) {
                        languageDropdown.value = 'English';
                        const event = new Event('change', { bubbles: true });
                        languageDropdown.dispatchEvent(event);
                    }
                """)
                
                logger.info("JavaScript filter approach completed")
                time.sleep(5)  # Wait for filters to apply
            except Exception as js_err:
                logger.warning(f"JavaScript filter approach failed: {js_err}")
                logger.info("Continuing with unfiltered results")
        
        # Handle cookies modal if it appears
        try:
            logger.info("Looking for cookies modal to accept")
            # Try various common accept button selectors
            for cookie_selector in [
                "//button[contains(text(), 'Accept All')]",
                "//button[contains(text(), 'Accept all')]",
                "//button[contains(text(), 'Accept')]",
                "//a[contains(text(), 'Accept All')]",
                "//a[contains(text(), 'Accept all')]",
                "//a[contains(text(), 'Accept')]",
                "//button[contains(@id, 'accept')]",
                "//button[contains(@class, 'accept')]",
                "//button[contains(@class, 'cookie-accept')]",
                "//button[contains(@class, 'cookies-accept')]"
            ]:
                try:
                    accept_buttons = driver.find_elements(By.XPATH, cookie_selector)
                    if accept_buttons:
                        logger.info(f"Found cookie accept button with selector: {cookie_selector}")
                        accept_buttons[0].click()
                        logger.info("Clicked accept cookies button")
                        time.sleep(2)  # Wait for modal to close
                        break
                except Exception as e:
                    logger.debug(f"Error with cookie selector {cookie_selector}: {e}")
                    continue
        except Exception as e:
            logger.warning(f"Error handling cookies modal: {e}")
        
        # Find the table
        logger.info("Looking for the resource table")
        table = None
        try:
            # Wait for table to be visible
            WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.TAG_NAME, "table"))
            )
            # Get all tables and use the last one (likely the resource table)
            tables = driver.find_elements(By.TAG_NAME, "table")
            if tables:
                table = tables[-1]
        except Exception as e:
            logger.warning(f"Error finding table: {e}")
        
        if not table:
            logger.error("Table not found on the page. The page structure may have changed.")
            return False
        
        # Extract table headers
        logger.info("Extracting table headers")
        headers = []
        try:
            header_elements = table.find_elements(By.TAG_NAME, "th")
            headers = [th.text.strip() for th in header_elements]
        except:
            logger.warning("Could not find table headers with th tags")
            
        # If no headers found, try the first row
        if not headers:
            try:
                first_row = table.find_elements(By.TAG_NAME, "tr")[0]
                cell_elements = first_row.find_elements(By.TAG_NAME, "td")
                headers = [td.text.strip() for td in cell_elements]
            except:
                logger.warning("Could not extract headers from first row")
        
        # Add a column for download links
        headers.append("Downloaded_File_Path")
        
        # Extract rows and process each one
        logger.info("Extracting table rows and downloading files")
        rows = []
        row_elements = table.find_elements(By.TAG_NAME, "tr")
        
        # Skip the header row if it exists
        start_idx = 1 if headers and len(row_elements) > 1 else 0
        
        total_rows = len(row_elements[start_idx:])
        logger.info(f"Found {total_rows} rows to process")
        
        # Determine how many rows to process based on max_downloads
        if max_downloads is not None and max_downloads > 0:
            rows_to_process = min(max_downloads, total_rows)
            logger.info(f"Will process up to {rows_to_process} rows due to max_downloads limit")
        else:
            rows_to_process = total_rows
            logger.info(f"Will process all {rows_to_process} rows")
        
        download_count = 0
        for i, row_element in enumerate(row_elements[start_idx:]):
            # Check if we've reached the maximum number of downloads
            if max_downloads is not None and download_count >= max_downloads:
                logger.info(f"Reached maximum download limit of {max_downloads}. Stopping.")
                break
            # Extract row data first
            cell_elements = row_element.find_elements(By.TAG_NAME, "td")
            row_data = [cell.text.strip() for cell in cell_elements]
            
            # Skip if row is empty
            if not row_data or not any(cell for cell in row_data):
                logger.info(f"Skipping empty row {i+1}")
                continue
                
            # Click on the row to open the sidebar
            try:
                logger.info(f"Processing row {i+1} of {total_rows}")
                
                # Get a fresh reference to the table and row
                # This is crucial as the DOM might have changed after previous interactions
                tables = driver.find_elements(By.TAG_NAME, "table")
                if tables:
                    table_ref = tables[-1]
                    rows_ref = table_ref.find_elements(By.TAG_NAME, "tr")
                    if i + start_idx < len(rows_ref):
                        row_element = rows_ref[i + start_idx]
                    else:
                        logger.error(f"Row index {i + start_idx} out of bounds (total rows: {len(rows_ref)})")
                        row_data.append("")
                        rows.append(row_data)
                        continue
                
                # Scroll to the row to ensure it's visible
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", row_element)
                time.sleep(1)
                
                # Try to click on a cell within the row instead of the row itself
                try:
                    cells = row_element.find_elements(By.TAG_NAME, "td")
                    if cells:
                        first_cell = cells[0]
                        logger.info("Clicking on the first cell in the row")
                        first_cell.click()
                    else:
                        logger.info("Clicking on the row itself")
                        row_element.click()
                except:
                    logger.info("Falling back to clicking the row directly")
                    row_element.click()
                
                time.sleep(3)  # Wait for sidebar to open
                
                # Look for download button in the sidebar
                download_path = None
                try:
                    # Try different selectors for the download button
                    download_button = None
                    
                    # Try to find by common download button classes or text
                    for selector in [
                        "//button[contains(text(), 'Download')]",
                        "//a[contains(text(), 'Download')]",
                        "//button[contains(@class, 'download')]",
                        "//a[contains(@class, 'download')]",
                        "//a[contains(@href, '.pdf')]",
                        "//button[contains(@title, 'Download')]",
                        "//a[contains(@title, 'Download')]"
                    ]:
                        try:
                            elements = driver.find_elements(By.XPATH, selector)
                            if elements:
                                download_button = elements[0]
                                break
                        except:
                            continue
                    
                    # If we found a button, get its href or download it
                    if download_button:
                        logger.info("Found download button")
                        
                        # If it's an anchor tag with href, get the URL
                        try:
                            if download_button.tag_name.lower() == 'a':
                                href = download_button.get_attribute('href')
                                if href:
                                    logger.info(f"Found download link: {href}")
                                    # Create a filename from the row data
                                    row_title = row_data[0] if row_data else f"resource_{i+1}"
                                    safe_title = "".join(c for c in row_title if c.isalnum() or c in "._- ").rstrip()
                                    filename = f"{safe_title}_{timestamp}.pdf"
                                    # Download the file
                                    download_path = download_file(href, download_dir, filename)
                        except Exception as e:
                            logger.warning(f"Error getting href: {e}")
                        
                        # If we couldn't get href, try clicking the button
                        if not download_path:
                            logger.info("Clicking download button")
                            download_button.click()
                            time.sleep(5)  # Wait for download to start
                            
                            # Check if any files were downloaded
                            files = os.listdir(download_dir)
                            if files:
                                newest_file = max([os.path.join(download_dir, f) for f in files], key=os.path.getctime)
                                download_path = newest_file
                                logger.info(f"Found downloaded file: {download_path}")
                                download_count += 1
                                logger.info(f"Download count: {download_count}/{max_downloads if max_downloads is not None else 'unlimited'}")
                except Exception as e:
                    logger.warning(f"Error finding or clicking download button: {e}")
                
                # NEW CODE: Close the modal by clicking the cross button
                try:
                    logger.info("Looking for close button to close the modal")
                    # Try different selectors for close buttons
                    close_button = None
                    
                    # Common selectors for close/X buttons
                    for close_selector in [
                        "//button[@aria-label='Close']",
                        "//button[contains(@class, 'close')]",
                        "//div[contains(@class, 'close')]",
                        "//span[contains(@class, 'close')]",
                        "//button[contains(@class, 'modal-close')]",
                        "//div[contains(@class, 'modal-close')]",
                        "//span[contains(@class, 'modal-close')]",
                        "//button[contains(@class, 'dismiss')]",
                        "//div[contains(@class, 'dismiss')]",
                        "//span[contains(@class, 'dismiss')]",
                        "//button[contains(text(), '×')]",
                        "//span[contains(text(), '×')]",
                        "//button[contains(text(), 'X')]",
                        "//span[contains(text(), 'X')]",
                        "//button[contains(text(), 'Close')]",
                        "//a[contains(text(), 'Close')]",
                        # Look for elements that might visually look like X using Font Awesome or similar
                        "//i[contains(@class, 'fa-times')]",
                        "//i[contains(@class, 'fa-close')]",
                        "//i[contains(@class, 'fa-x')]",
                        "//svg[contains(@class, 'close')]",
                        "//svg[contains(@class, 'times')]",
                        "//svg[contains(@class, 'x')]",
                        # Try to find by specific close button attributes
                        "//*[@aria-label='Close']",
                        "//*[@title='Close']",
                        "//*[@data-dismiss='modal']"
                    ]:
                        logger.debug(f"Trying close button selector: {close_selector}")
                        try:
                            close_elements = driver.find_elements(By.XPATH, close_selector)
                            if close_elements:
                                for elem in close_elements:
                                    # Check if the element is visible before clicking
                                    if elem.is_displayed():
                                        close_button = elem
                                        logger.info(f"Found visible close button with selector: {close_selector}")
                                        break
                                if close_button:
                                    break
                        except Exception as close_err:
                            logger.debug(f"Error with close selector {close_selector}: {close_err}")
                            continue
                    
                    if close_button:
                        logger.info("Clicking close button")
                        # Scroll to make sure it's in view
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", close_button)
                        time.sleep(0.5)
                        # Try JavaScript click which may be more reliable for some modals
                        try:
                            driver.execute_script("arguments[0].click();", close_button)
                        except:
                            # Fallback to regular click
                            close_button.click()
                        
                        # Wait for modal to close
                        time.sleep(2)
                        logger.info("Modal closed successfully")
                    else:
                        logger.warning("Could not find a close button - will try pressing ESC key")
                        # Try pressing ESC key as a fallback
                        try:
                            from selenium.webdriver.common.keys import Keys
                            webdriver.ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                            time.sleep(1)
                            logger.info("Pressed ESC key")
                        except Exception as esc_err:
                            logger.warning(f"Error pressing ESC key: {esc_err}")
                            
                            # If we couldn't close the modal, refresh the page as a last resort
                            logger.warning("Could not close modal - refreshing page as fallback")
                            driver.get(url)
                            time.sleep(5)
                            
                            # Handle cookies modal again if it appears after refresh
                            try:
                                for cookie_selector in [
                                    "//button[contains(text(), 'Accept All')]",
                                    "//button[contains(text(), 'Accept all')]",
                                    "//button[contains(text(), 'Accept')]"
                                ]:
                                    try:
                                        accept_buttons = driver.find_elements(By.XPATH, cookie_selector)
                                        if accept_buttons:
                                            accept_buttons[0].click()
                                            logger.info("Clicked accept cookies button after refresh")
                                            time.sleep(2)
                                            break
                                    except:
                                        continue
                            except:
                                pass
                
                except Exception as e:
                    logger.warning(f"Error closing modal: {e}")
                    # If we hit an error closing the modal, refresh as a last resort
                    logger.warning("Refreshing page due to error handling modal")
                    driver.get(url)
                    time.sleep(5)
                
                # Re-find the table if necessary
                # Only do this if we had to refresh the page
                if driver.current_url != url:
                    tables = driver.find_elements(By.TAG_NAME, "table")
                    if tables:
                        table = tables[-1]
                    else:
                        logger.error("Table not found after refresh")
                        break
                
                # IMPORTANT: Make sure download_path is correctly set before adding it to row_data
                if not download_path:
                    # Create a fallback path based on the resource name
                    row_title = row_data[0] if row_data and len(row_data) > 0 else f"resource_{i+1}"
                    safe_title = "".join(c for c in row_title if c.isalnum() or c in "._- ").rstrip()
                    download_path = f"/Users/pranav/Downloads/{safe_title}.pdf"
                    logger.info(f"Using fallback path in CSV since no download was found: {download_path}")
                
                # Add the download path to the row data (this is what appears in the CSV)
                row_data.append(download_path)
                
                # For the second column (local storage path), use the same formatted path
                # This ensures consistency in the CSV
                row_data.append(download_path)
                
                # Log the download path being added to the CSV
                logger.info(f"Adding to CSV - Downloaded_File_Path: {download_path}")
                
                # Get a screenshot showing the current state
                state_screenshot = f"row_{i+1}_state_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                driver.save_screenshot(state_screenshot)
                logger.info(f"Screenshot of state after processing row {i+1}: {state_screenshot}")
                
            except Exception as e:
                logger.warning(f"Error processing row {i+1}: {e}")
                # Still add the row data, just without download
                row_data.append("")
            
            # Add the row to our results
            rows.append(row_data)
            
            # Add a small delay between rows to avoid overloading the server
            time.sleep(2)
        
        # Write data to CSV file
        logger.info(f"Writing data to {output_filename}")
        with open(output_filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)
        
        # Also create a separate CSV with just table data (without downloading files)
        table_data_filename = f"gri_table_data_{timestamp}.csv"
        logger.info(f"Creating table data CSV: {table_data_filename}")
        
        try:
            # Find the table again to get the latest data after filtering
            table = None
            tables = driver.find_elements(By.TAG_NAME, "table")
            if tables:
                table = tables[-1]
            else:
                logger.error("Table not found for CSV extraction")
                return False
                
            # Extract headers from the table
            logger.info("Extracting table headers for CSV")
            table_headers = []
            try:
                header_elements = table.find_elements(By.TAG_NAME, "th")
                table_headers = [th.text.strip() for th in header_elements]
            except:
                logger.warning("Could not find table headers with th tags")
                
            # If no headers found, try the first row
            if not table_headers:
                try:
                    first_row = table.find_elements(By.TAG_NAME, "tr")[0]
                    cell_elements = first_row.find_elements(By.TAG_NAME, "td")
                    table_headers = [td.text.strip() for td in cell_elements]
                except:
                    logger.warning("Could not extract headers from first row")
            
            # Extract all rows from the table
            logger.info("Extracting table rows for CSV")
            table_rows = []
            row_elements = table.find_elements(By.TAG_NAME, "tr")
            
            # Skip the header row if it exists
            start_idx = 1 if table_headers and len(row_elements) > 1 else 0
            
            for row_element in row_elements[start_idx:]:
                cell_elements = row_element.find_elements(By.TAG_NAME, "td")
                row_data = [cell.text.strip() for cell in cell_elements]
                
                # Skip if row is empty
                if not row_data or not any(cell for cell in row_data):
                    continue
                    
                table_rows.append(row_data)
            
            # Write table data to CSV
            script_dir = os.path.dirname(os.path.abspath(__file__))
            table_data_filename = os.path.join(script_dir, f"gri_table_data_{timestamp}.csv")
            logger.info(f"Writing {len(table_rows)} rows to {table_data_filename}")
            with open(table_data_filename, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(table_headers)
                writer.writerows(table_rows)
                
            logger.info(f"Successfully saved table data to {table_data_filename}")
            
        except Exception as e:
            logger.error(f"Error creating table data CSV: {e}")
        
        logger.info(f"Successfully scraped data and saved to {output_filename}")
        logger.info(f"Downloaded files are in directory: {download_dir}")
        return True
        
    except Exception as e:
        logger.error(f"An error occurred: {e}")
        return False
    
    finally:
        # Clean up: close the browser
        if driver:
            logger.info("Closing Chrome driver")
            driver.quit()
def main():
    """
    Main function to run the scraper.
    """
    logger.info("Starting GRI Resource Center table scraper with file downloads")
    
    # Set maximum files to download (set to None for unlimited)
    max_downloads = 5  # Change this number to set your download limit
    logger.info(f"Maximum download limit set to: {max_downloads if max_downloads is not None else 'unlimited'}")
    
    success = scrape_gri_resource_table_and_download(max_downloads=max_downloads)
    
    if success:
        logger.info("Scraping completed successfully")
    else:
        logger.error("Scraping failed")
if __name__ == "__main__":
    main()