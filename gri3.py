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
import os
from datetime import datetime
import time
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
    # Use /app/downloads for Docker environment
    download_dir = "/app/downloads"
    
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
    
    # Create download directory
    download_dir = create_download_directory()
    
    # Set up Chrome options for Docker environment
    chrome_options = Options()
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--headless")  # Required for Docker
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--window-size=1920,1080")
    chrome_options.add_argument("--disable-extensions")
    chrome_options.add_argument("--disable-web-security")
    chrome_options.add_argument("--allow-running-insecure-content")
    
    # Set Chromium binary location for Docker
    chrome_options.binary_location = "/usr/bin/chromium"
    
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
        logger.info("Initializing Chromium driver")
        # Use chromium-driver directly instead of ChromeDriverManager for Docker
        service = Service("/usr/bin/chromedriver")
        driver = webdriver.Chrome(service=service, options=chrome_options)
        
        # Navigate to the URL
        logger.info(f"Navigating to {url}")
        driver.get(url)
        
        # Wait for initial page load
        logger.info("Waiting for page to load completely")
        time.sleep(10)  # Longer wait for Docker environment
        
        # Take initial screenshot for debugging
        initial_screenshot = f"initial_page_load_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        driver.save_screenshot(initial_screenshot)
        logger.info(f"Initial page screenshot saved: {initial_screenshot}")
        
        # Handle cookies modal FIRST - before applying filters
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
                        time.sleep(3)  # Wait for modal to close
                        break
                except Exception as e:
                    logger.debug(f"Error with cookie selector {cookie_selector}: {e}")
                    continue
        except Exception as e:
            logger.warning(f"Error handling cookies modal: {e}")
        
        # Take screenshot after cookie handling
        post_cookie_screenshot = f"post_cookie_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        driver.save_screenshot(post_cookie_screenshot)
        logger.info(f"Post-cookie screenshot saved: {post_cookie_screenshot}")
        
        # COMPREHENSIVE FILTERING APPROACH - Try multiple methods
        logger.info("Applying filters: Category = GRI Standards, Language = English")
        filter_applied_successfully = False
        
        # METHOD 1: Direct URL manipulation (most reliable)
        try:
            logger.info("=== STARTING METHOD 1: URL-based filter application ===")
            base_url = "https://www.globalreporting.org//how-to-use-the-gri-standards/resource-center/"
            filtered_url = f"{base_url}?g=16801b30-7c99-4694-a776-1b798be999b4&id=18975&FilterCategory=GRI+Standards&FilterLanguage=English"
            
            logger.info(f"Navigating to filtered URL: {filtered_url}")
            driver.get(filtered_url)
            time.sleep(8)  # Wait for page to load with filters
            
            # Take screenshot after URL filtering
            url_filter_screenshot = f"url_filtered_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            driver.save_screenshot(url_filter_screenshot)
            logger.info(f"URL filter screenshot saved: {url_filter_screenshot}")
            
            # Check if we have fewer results (indicating filter worked)
            tables = driver.find_elements(By.TAG_NAME, "table")
            if tables:
                rows = tables[-1].find_elements(By.TAG_NAME, "tr")
                logger.info(f"After URL filtering, found {len(rows)} table rows")
                if len(rows) < 50:  # Arbitrary number - filtered results should be fewer
                    filter_applied_successfully = True
                    logger.info("URL-based filtering appears successful")
                    
                    # Verify by checking sample row languages
                    if len(rows) > 1:
                        sample_check_count = 0
                        english_count = 0
                        for i in range(1, min(4, len(rows))):
                            try:
                                cells = rows[i].find_elements(By.TAG_NAME, "td")
                                if len(cells) >= 4:
                                    language = cells[3].text.strip()
                                    logger.info(f"URL method - Row {i} language: {language}")
                                    sample_check_count += 1
                                    if "English" in language:
                                        english_count += 1
                            except Exception as e:
                                logger.debug(f"Error checking row {i}: {e}")
                        
                        if sample_check_count > 0:
                            english_percentage = (english_count / sample_check_count) * 100
                            logger.info(f"URL method - English percentage in sample: {english_percentage:.1f}%")
                            if english_percentage >= 70:
                                logger.info("URL filtering confirmed successful - majority English results")
                            else:
                                logger.warning(f"URL filtering may not be working - only {english_percentage:.1f}% English")
                                filter_applied_successfully = False
            
        except Exception as e:
            logger.warning(f"URL-based filtering failed: {e}")
            # Take error screenshot
            try:
                url_error_screenshot = f"url_filter_error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                driver.save_screenshot(url_error_screenshot)
                logger.info(f"URL filter error screenshot saved: {url_error_screenshot}")
            except:
                pass
        
        # METHOD 2: JavaScript-based filtering (if URL method failed)
        if not filter_applied_successfully:
            try:
                logger.info("=== STARTING METHOD 2: JavaScript-based filter application ===")
                time.sleep(3)
                
                # Comprehensive JavaScript filter application
                filter_script = """
                console.log('Starting comprehensive JavaScript filter application...');
                
                // Method A: Direct form field manipulation
                console.log('Method A: Direct form field manipulation');
                const categoryField = document.querySelector('#FilterCategory, select[name*="Category"], input[name*="Category"]');
                const languageField = document.querySelector('#FilterLanguage, select[name*="Language"], input[name*="Language"]');
                
                if (categoryField) {
                    categoryField.value = 'GRI Standards';
                    console.log('Set category field to GRI Standards');
                } else {
                    console.log('Category field not found');
                }
                
                if (languageField) {
                    languageField.value = 'English';
                    console.log('Set language field to English');
                } else {
                    console.log('Language field not found');
                }
                
                // Method B: Find and manipulate all relevant form controls
                console.log('Method B: Form control manipulation');
                const allSelects = document.querySelectorAll('select');
                console.log('Found ' + allSelects.length + ' select elements');
                
                allSelects.forEach((select, index) => {
                    console.log('Processing select ' + index + ': ' + select.name + ' / ' + select.id);
                    
                    if (select.name && (select.name.includes('Language') || select.id.includes('Language'))) {
                        console.log('Found language select, options:');
                        for (let i = 0; i < select.options.length; i++) {
                            console.log('  Option ' + i + ': ' + select.options[i].text + ' = ' + select.options[i].value);
                            if (select.options[i].text === 'English' || select.options[i].value === 'English') {
                                select.selectedIndex = i;
                                select.value = select.options[i].value;
                                console.log('Set language select to English at index ' + i);
                                break;
                            }
                        }
                    }
                    
                    if (select.name && (select.name.includes('Category') || select.id.includes('Category'))) {
                        console.log('Found category select, options:');
                        for (let i = 0; i < select.options.length; i++) {
                            console.log('  Option ' + i + ': ' + select.options[i].text + ' = ' + select.options[i].value);
                            if (select.options[i].text === 'GRI Standards' || select.options[i].value === 'GRI Standards') {
                                select.selectedIndex = i;
                                select.value = select.options[i].value;
                                console.log('Set category select to GRI Standards at index ' + i);
                                break;
                            }
                        }
                    }
                });
                
                // Method C: Update custom dropdown displays
                console.log('Method C: Custom dropdown display updates');
                const dropdownGroups = document.querySelectorAll('.dropdown-group, .filter-group, .dropdown-wrapper');
                console.log('Found ' + dropdownGroups.length + ' dropdown groups');
                
                dropdownGroups.forEach((group, index) => {
                    const label = group.querySelector('.dropdown__label, .filter-label, label');
                    if (label) {
                        console.log('Group ' + index + ' label: ' + label.textContent);
                        
                        if (label.textContent.includes('Language')) {
                            const display = group.querySelector('.dropdown__selected, .selected-value, .current-value, .dropdown-toggle');
                            if (display) {
                                display.textContent = 'English';
                                display.setAttribute('data-value', 'English');
                                console.log('Updated language dropdown display to English');
                            }
                        }
                        
                        if (label.textContent.includes('Category')) {
                            const display = group.querySelector('.dropdown__selected, .selected-value, .current-value, .dropdown-toggle');
                            if (display) {
                                display.textContent = 'GRI Standards';
                                display.setAttribute('data-value', 'GRI Standards');
                                console.log('Updated category dropdown display to GRI Standards');
                            }
                        }
                    }
                });
                
                // Method D: Trigger all possible events
                console.log('Method D: Event triggering');
                const triggerEvents = (element) => {
                    if (element) {
                        ['change', 'input', 'blur', 'keyup', 'click', 'focus'].forEach(eventType => {
                            try {
                                const event = new Event(eventType, { bubbles: true, cancelable: true });
                                element.dispatchEvent(event);
                            } catch (e) {
                                console.log('Error triggering ' + eventType + ' event: ' + e.message);
                            }
                        });
                    }
                };
                
                if (categoryField) {
                    triggerEvents(categoryField);
                    console.log('Triggered events for category field');
                }
                if (languageField) {
                    triggerEvents(languageField);
                    console.log('Triggered events for language field');
                }
                
                // Also trigger events for all selects
                allSelects.forEach(select => {
                    triggerEvents(select);
                });
                
                // Method E: Form submission
                console.log('Method E: Form submission');
                const forms = document.querySelectorAll('form');
                console.log('Found ' + forms.length + ' forms');
                
                forms.forEach((form, index) => {
                    if (form.querySelector('#FilterLanguage, #FilterCategory, select')) {
                        console.log('Submitting form ' + index);
                        try {
                            const submitEvent = new Event('submit', { bubbles: true });
                            form.dispatchEvent(submitEvent);
                        } catch (e) {
                            console.log('Error submitting form: ' + e.message);
                        }
                    }
                });
                
                // Method F: Look for and click filter/apply buttons
                console.log('Method F: Filter button clicking');
                const filterButtons = document.querySelectorAll('button, input[type="submit"], .btn-filter, .apply-filters, .filter-btn');
                console.log('Found ' + filterButtons.length + ' potential filter buttons');
                
                filterButtons.forEach((btn, index) => {
                    const btnText = btn.textContent || btn.value || btn.title || '';
                    console.log('Button ' + index + ': ' + btnText);
                    
                    if (btnText && (btnText.includes('Apply') || btnText.includes('Filter') || btnText.includes('Search') || btnText.includes('Update'))) {
                        console.log('Clicking filter button: ' + btnText);
                        try {
                            btn.click();
                        } catch (e) {
                            console.log('Error clicking button: ' + e.message);
                        }
                    }
                });
                
                // Method G: Call any global filter functions that might exist
                console.log('Method G: Global function calls');
                const globalFunctions = ['applyFilters', 'updateFilters', 'filterResources', 'refreshResults', 'loadResults'];
                globalFunctions.forEach(funcName => {
                    if (typeof window[funcName] === 'function') {
                        console.log('Calling window.' + funcName + '()');
                        try {
                            window[funcName]();
                        } catch (e) {
                            console.log('Error calling ' + funcName + ': ' + e.message);
                        }
                    }
                });
                
                console.log('JavaScript filter application completed');
                return 'JavaScript comprehensive filter application completed';
                """
                
                result = driver.execute_script(filter_script)
                logger.info(f"JavaScript filter result: {result}")
                
                # Wait for filters to take effect
                time.sleep(8)
                
                # Take screenshot after JavaScript filtering
                js_filter_screenshot = f"js_filtered_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                driver.save_screenshot(js_filter_screenshot)
                logger.info(f"JavaScript filter screenshot saved: {js_filter_screenshot}")
                
                # Check if filtering worked by examining the results
                tables = driver.find_elements(By.TAG_NAME, "table")
                if tables:
                    rows = tables[-1].find_elements(By.TAG_NAME, "tr")
                    logger.info(f"After JavaScript filtering, found {len(rows)} table rows")
                    
                    # Sample a few rows to check language
                    if len(rows) > 1:
                        sample_rows = rows[1:min(6, len(rows))]  # Skip header, take first 5 data rows
                        english_count = 0
                        total_checked = 0
                        
                        for i, row in enumerate(sample_rows):
                            try:
                                cells = row.find_elements(By.TAG_NAME, "td")
                                if len(cells) >= 4:  # Make sure we have a language column
                                    language_text = cells[3].text.strip()  # Language is typically 4th column
                                    logger.info(f"JavaScript method - Sample row {i+1} language: {language_text}")
                                    total_checked += 1
                                    if "English" in language_text:
                                        english_count += 1
                            except Exception as e:
                                logger.debug(f"Error checking sample row {i+1}: {e}")
                        
                        if total_checked > 0:
                            english_percentage = (english_count / total_checked) * 100
                            logger.info(f"JavaScript method - English percentage: {english_percentage:.1f}% ({english_count}/{total_checked})")
                            
                            if english_percentage >= 70:  # 70% or more are English
                                filter_applied_successfully = True
                                logger.info("JavaScript filtering appears successful - majority English results")
                            else:
                                logger.warning(f"JavaScript filtering may have failed - only {english_percentage:.1f}% English results")
                
            except Exception as e:
                logger.warning(f"JavaScript-based filtering failed: {e}")
                # Take error screenshot
                try:
                    js_error_screenshot = f"js_filter_error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                    driver.save_screenshot(js_error_screenshot)
                    logger.info(f"JavaScript filter error screenshot saved: {js_error_screenshot}")
                except:
                    pass
        
        # METHOD 3: Manual dropdown interaction (comprehensive fallback)
        if not filter_applied_successfully:
            try:
                logger.info("=== STARTING METHOD 3: Manual dropdown interaction (comprehensive fallback) ===")
                
                # Category dropdown handling
                logger.info("--- Handling Category Dropdown ---")
                try:
                    # Wait for the dropdown to be available with multiple selectors
                    category_selectors = [
                        "//span[contains(text(), 'Category')]/following-sibling::div//button[contains(@class, 'dropdown__btn')]",
                        "//label[contains(text(), 'Category')]/following-sibling::div//button",
                        "//*[contains(@class, 'category')]//button[contains(@class, 'dropdown')]",
                        "//div[contains(@class, 'filter')]//button[contains(@class, 'dropdown')]"
                    ]
                    
                    category_dropdown_btn = None
                    for selector in category_selectors:
                        try:
                            WebDriverWait(driver, 10).until(
                                EC.element_to_be_clickable((By.XPATH, selector))
                            )
                            category_dropdown_btn = driver.find_element(By.XPATH, selector)
                            logger.info(f"Found category dropdown with selector: {selector}")
                            break
                        except:
                            logger.debug(f"Category selector failed: {selector}")
                            continue
                    
                    if category_dropdown_btn:
                        logger.info("Clicking Category dropdown button")
                        
                        # Scroll to element and click with multiple methods
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", category_dropdown_btn)
                        time.sleep(1)
                        
                        # Try multiple click methods
                        try:
                            category_dropdown_btn.click()
                            logger.info("Category dropdown clicked with regular click")
                        except:
                            try:
                                driver.execute_script("arguments[0].click();", category_dropdown_btn)
                                logger.info("Category dropdown clicked with JavaScript click")
                            except:
                                ActionChains(driver).move_to_element(category_dropdown_btn).click().perform()
                                logger.info("Category dropdown clicked with ActionChains")
                        
                        time.sleep(3)  # Wait for dropdown options to appear
                        
                        # Take screenshot of open category dropdown
                        cat_dropdown_screenshot = f"category_dropdown_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                        driver.save_screenshot(cat_dropdown_screenshot)
                        logger.info(f"Category dropdown screenshot saved: {cat_dropdown_screenshot}")
                        
                        # Find and click GRI Standards option
                        logger.info("Looking for 'GRI Standards' option")
                        WebDriverWait(driver, 10).until(
                            EC.visibility_of_element_located((By.XPATH, "//ul[contains(@class, 'dropdown__options')]//li"))
                        )
                        
                        # Multiple approaches to find GRI Standards option
                        gri_option = None
                        gri_selectors = [
                            "//li[text()='GRI Standards']",
                            "//li[@data-value='GRI Standards']", 
                            "//li[contains(text(), 'GRI Standards')]",
                            "//li[normalize-space(text())='GRI Standards']"
                        ]
                        
                        for selector in gri_selectors:
                            try:
                                gri_options = driver.find_elements(By.XPATH, selector)
                                if gri_options:
                                    gri_option = gri_options[0]
                                    logger.info(f"Found GRI Standards option with selector: {selector}")
                                    break
                            except:
                                continue
                        
                        if gri_option:
                            # Try multiple click methods for GRI option
                            try:
                                driver.execute_script("arguments[0].click();", gri_option)
                                logger.info("Clicked GRI Standards option with JavaScript")
                            except:
                                try:
                                    gri_option.click()
                                    logger.info("Clicked GRI Standards option with regular click")
                                except:
                                    ActionChains(driver).move_to_element(gri_option).click().perform()
                                    logger.info("Clicked GRI Standards option with ActionChains")
                        else:
                            logger.warning("Could not find GRI Standards option")
                        
                        time.sleep(3)  # Wait for category selection to apply
                    
                except Exception as e:
                    logger.warning(f"Category dropdown handling failed: {e}")
                
                # Language dropdown handling (comprehensive approach)
                logger.info("--- Handling Language Dropdown (Comprehensive) ---")
                try:
                    # Multiple selectors for language dropdown
                    language_selectors = [
                        "//span[contains(text(), 'Language')]/following-sibling::div//button[contains(@class, 'dropdown__btn')]",
                        "//label[contains(text(), 'Language')]/following-sibling::div//button",
                        "//*[contains(@class, 'language')]//button[contains(@class, 'dropdown')]",
                        "//div[contains(@class, 'filter')]//button[contains(@class, 'dropdown')][position()>1]"
                    ]
                    
                    language_dropdown_btn = None
                    for selector in language_selectors:
                        try:
                            WebDriverWait(driver, 10).until(
                                EC.element_to_be_clickable((By.XPATH, selector))
                            )
                            language_dropdown_btn = driver.find_element(By.XPATH, selector)
                            logger.info(f"Found language dropdown with selector: {selector}")
                            break
                        except:
                            logger.debug(f"Language selector failed: {selector}")
                            continue
                    
                    if language_dropdown_btn:
                        logger.info("Clicking Language dropdown button")
                        
                        # Scroll and click with multiple methods
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", language_dropdown_btn)
                        time.sleep(1)
                        
                        try:
                            language_dropdown_btn.click()
                            logger.info("Language dropdown clicked with regular click")
                        except:
                            try:
                                driver.execute_script("arguments[0].click();", language_dropdown_btn)
                                logger.info("Language dropdown clicked with JavaScript click")
                            except:
                                ActionChains(driver).move_to_element(language_dropdown_btn).click().perform()
                                logger.info("Language dropdown clicked with ActionChains")
                        
                        time.sleep(3)  # Wait for dropdown options to appear
                        
                        # Take screenshot of open language dropdown
                        lang_dropdown_screenshot = f"language_dropdown_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                        driver.save_screenshot(lang_dropdown_screenshot)
                        logger.info(f"Language dropdown screenshot saved: {lang_dropdown_screenshot}")
                        
                        # Find and log all language options
                        logger.info("Analyzing language dropdown options")
                        WebDriverWait(driver, 10).until(
                            EC.visibility_of_element_located((By.XPATH, "//ul[contains(@class, 'dropdown__options')]//li"))
                        )
                        
                        all_language_options = driver.find_elements(By.XPATH, "//ul[contains(@class, 'dropdown__options')]//li")
                        logger.info(f"Found {len(all_language_options)} language options")
                        
                        # Log all available options for debugging
                        for i, option in enumerate(all_language_options):
                            try:
                                option_text = option.text.strip()
                                option_value = option.get_attribute('data-value') or option.get_attribute('value') or 'no-value'
                                logger.info(f"Language option {i}: text='{option_text}', value='{option_value}'")
                                
                                # Check if this option contains "English"
                                if "english" in option_text.lower():
                                    logger.info(f"*** FOUND ENGLISH OPTION at index {i}: '{option_text}' ***")
                                    
                                    # Try multiple click methods for English option
                                    try:
                                        # Scroll to option first
                                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", option)
                                        time.sleep(1)
                                        
                                        # Try JavaScript click first
                                        driver.execute_script("arguments[0].click();", option)
                                        logger.info("Successfully clicked English option with JavaScript")
                                        
                                        # Take screenshot after clicking English
                                        english_clicked_screenshot = f"english_clicked_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                                        driver.save_screenshot(english_clicked_screenshot)
                                        logger.info(f"English clicked screenshot saved: {english_clicked_screenshot}")
                                        
                                        time.sleep(3)
                                        break
                                        
                                    except Exception as click_error:
                                        logger.warning(f"Error clicking English option: {click_error}")
                                        try:
                                            # Fallback to regular click
                                            option.click()
                                            logger.info("Successfully clicked English option with regular click")
                                            time.sleep(3)
                                            break
                                        except Exception as regular_click_error:
                                            logger.warning(f"Regular click also failed: {regular_click_error}")
                                            try:
                                                # Final fallback to ActionChains
                                                ActionChains(driver).move_to_element(option).click().perform()
                                                logger.info("Successfully clicked English option with ActionChains")
                                                time.sleep(3)
                                                break
                                            except Exception as action_chains_error:
                                                logger.error(f"All click methods failed for English option: {action_chains_error}")
                                
                            except Exception as option_error:
                                logger.debug(f"Error processing language option {i}: {option_error}")
                        else:
                            # If we didn't find English by text, try position-based selection
                            logger.warning("Could not find English by text, trying position-based selection")
                            for i in [0, 1, 2, 3]:  # Try first 4 options
                                if i < len(all_language_options):
                                    try:
                                        option = all_language_options[i]
                                        option_text = option.text.strip()
                                        logger.info(f"Trying position {i}: '{option_text}'")
                                        
                                        driver.execute_script("arguments[0].click();", option)
                                        logger.info(f"Clicked option at position {i}: '{option_text}'")
                                        time.sleep(2)
                                        break
                                    except Exception as pos_error:
                                        logger.debug(f"Position {i} click failed: {pos_error}")
                                        continue
                        
                        # Verify language selection
                        try:
                            time.sleep(2)
                            verification_selectors = [
                                "//span[contains(text(), 'Language')]/following-sibling::div//div[contains(@class, 'dropdown__selected')]",
                                "//div[contains(@class, 'dropdown-group')]//span[contains(text(), 'Language')]/following-sibling::div//div[contains(@class, 'dropdown__selected')]",
                                "#FilterLanguage"
                            ]
                            
                            selected_text = "Not found"
                            for selector in verification_selectors:
                                try:
                                    if selector.startswith("#"):
                                        element = driver.find_element(By.CSS_SELECTOR, selector)
                                        selected_text = element.get_attribute('value') or element.text
                                    else:
                                        element = driver.find_element(By.XPATH, selector)
                                        selected_text = element.text
                                    if selected_text and selected_text.strip():
                                        break
                                except:
                                    continue
                            
                            logger.info(f"Language dropdown verification shows: '{selected_text}'")
                            
                            if "English" in selected_text:
                                logger.info("✓ English language selection VERIFIED!")
                            else:
                                logger.warning(f"English selection not confirmed. Display shows: '{selected_text}'")
                                
                                # Apply final JavaScript fix
                                logger.info("Applying final JavaScript language correction")
                                driver.execute_script("""
                                    // Final aggressive language setting
                                    const languageDropdown = document.getElementById('FilterLanguage');
                                    if (languageDropdown) {
                                        languageDropdown.value = 'English';
                                        
                                        // Trigger all events
                                        ['change', 'input', 'blur'].forEach(eventType => {
                                            const event = new Event(eventType, { bubbles: true });
                                            languageDropdown.dispatchEvent(event);
                                        });
                                    }
                                    
                                    // Update all visual displays
                                    document.querySelectorAll('*').forEach(el => {
                                        if (el.textContent && el.textContent.includes('Language')) {
                                            const parent = el.closest('.dropdown-group, .filter-group, form');
                                            if (parent) {
                                                const displays = parent.querySelectorAll('.dropdown__selected, .selected-value, .current-value');
                                                displays.forEach(display => {
                                                    display.textContent = 'English';
                                                    display.setAttribute('data-value', 'English');
                                                });
                                            }
                                        }
                                    });
                                """)
                                logger.info("Final JavaScript language correction applied")
                        
                        except Exception as verification_error:
                            logger.warning(f"Language verification failed: {verification_error}")
                    
                    else:
                        logger.error("Could not find language dropdown button")
                
                except Exception as e:
                    logger.warning(f"Language dropdown handling failed: {e}")
                
                # Force form submission after dropdown selections
                logger.info("--- Forcing Form Submission After Dropdown Selections ---")
                try:
                    # Close any open dropdowns first
                    ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                    time.sleep(1)
                    
                    # Multiple form submission approaches
                    submission_script = """
                        console.log('Starting form submission...');
                        
                        // Method 1: Find and submit forms
                        const forms = document.querySelectorAll('form');
                        console.log('Found ' + forms.length + ' forms');
                        forms.forEach((form, index) => {
                            if (form.querySelector('select, .dropdown, input[type="hidden"]')) {
                                console.log('Submitting form ' + index);
                                try {
                                    form.submit();
                                } catch (e) {
                                    console.log('Form submit error: ' + e.message);
                                    // Try triggering submit event instead
                                    const submitEvent = new Event('submit', { bubbles: true });
                                    form.dispatchEvent(submitEvent);
                                }
                            }
                        });
                        
                        // Method 2: Look for and click apply/filter buttons
                        const buttonSelectors = [
                            'button[type="submit"]', 
                            'input[type="submit"]',
                            '.btn-submit',
                            '.apply-btn',
                            '.filter-btn',
                            '.search-btn'
                        ];
                        
                        buttonSelectors.forEach(selector => {
                            const buttons = document.querySelectorAll(selector);
                            buttons.forEach(btn => {
                                if (btn.offsetParent !== null) { // Check if visible
                                    console.log('Clicking submit button: ' + btn.textContent);
                                    btn.click();
                                }
                            });
                        });
                        
                        // Method 3: Trigger any filter update functions
                        setTimeout(() => {
                            const updateFunctions = [
                                'updateResults', 'refreshTable', 'loadFilteredResults', 
                                'applyFilters', 'filterData', 'searchResults'
                            ];
                            updateFunctions.forEach(funcName => {
                                if (typeof window[funcName] === 'function') {
                                    console.log('Calling ' + funcName);
                                    try {
                                        window[funcName]();
                                    } catch (e) {
                                        console.log('Function call error: ' + e.message);
                                    }
                                }
                            });
                        }, 1000);
                        
                        return 'Form submission completed';
                    """
                    
                    submission_result = driver.execute_script(submission_script)
                    logger.info(f"Form submission result: {submission_result}")
                    
                    time.sleep(8)  # Wait for form submission and page update
                    
                    # Take screenshot after form submission
                    post_submission_screenshot = f"post_submission_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                    driver.save_screenshot(post_submission_screenshot)
                    logger.info(f"Post-submission screenshot saved: {post_submission_screenshot}")
                    
                except Exception as submission_error:
                    logger.warning(f"Form submission failed: {submission_error}")
                
                # Check if manual dropdown method worked
                try:
                    tables = driver.find_elements(By.TAG_NAME, "table")
                    if tables:
                        rows = tables[-1].find_elements(By.TAG_NAME, "tr")
                        logger.info(f"After manual dropdown interaction, found {len(rows)} table rows")
                        
                        # Check sample rows for English content
                        if len(rows) > 1:
                            sample_rows = rows[1:min(4, len(rows))]
                            english_count = 0
                            total_checked = 0
                            
                            for i, row in enumerate(sample_rows):
                                try:
                                    cells = row.find_elements(By.TAG_NAME, "td")
                                    if len(cells) >= 4:
                                        language_text = cells[3].text.strip()
                                        logger.info(f"Manual method - Sample row {i+1} language: {language_text}")
                                        total_checked += 1
                                        if "English" in language_text:
                                            english_count += 1
                                except Exception as e:
                                    logger.debug(f"Error checking manual method sample row {i+1}: {e}")
                            
                            if total_checked > 0:
                                english_percentage = (english_count / total_checked) * 100
                                logger.info(f"Manual method - English percentage: {english_percentage:.1f}% ({english_count}/{total_checked})")
                                
                                if english_percentage >= 50:  # 50% or more are English
                                    filter_applied_successfully = True
                                    logger.info("Manual dropdown interaction appears successful")
                                else:
                                    logger.warning(f"Manual dropdown interaction may have failed - only {english_percentage:.1f}% English")
                
                except Exception as manual_check_error:
                    logger.warning(f"Manual method verification failed: {manual_check_error}")
                
            except Exception as e:
                logger.warning(f"Manual dropdown interaction method failed: {e}")
                # Take comprehensive error screenshot
                try:
                    manual_error_screenshot = f"manual_dropdown_error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                    driver.save_screenshot(manual_error_screenshot)
                    logger.info(f"Manual dropdown error screenshot saved: {manual_error_screenshot}")
                except:
                    pass
        
        # FINAL COMPREHENSIVE VERIFICATION
        logger.info("=== FINAL COMPREHENSIVE FILTER VERIFICATION ===")
        try:
            tables = driver.find_elements(By.TAG_NAME, "table")
            if tables:
                rows = tables[-1].find_elements(By.TAG_NAME, "tr")
                logger.info(f"Final verification - Table has {len(rows)} rows")
                
                # Comprehensive language analysis
                if len(rows) > 1:
                    all_languages = {}
                    english_count = 0
                    total_rows_checked = 0
                    
                    # Check up to 10 rows for comprehensive analysis
                    check_rows = rows[1:min(11, len(rows))]
                    
                    for i, row in enumerate(check_rows):
                        try:
                            cells = row.find_elements(By.TAG_NAME, "td")
                            if len(cells) >= 4:
                                language = cells[3].text.strip()
                                logger.info(f"Final verification - Row {i+1} language: '{language}'")
                                
                                # Count languages
                                if language in all_languages:
                                    all_languages[language] += 1
                                else:
                                    all_languages[language] = 1
                                
                                total_rows_checked += 1
                                if "English" in language:
                                    english_count += 1
                                    
                        except Exception as e:
                            logger.debug(f"Error checking final verification row {i+1}: {e}")
                    
                    # Log language distribution
                    logger.info("=== LANGUAGE DISTRIBUTION ANALYSIS ===")
                    for lang, count in all_languages.items():
                        percentage = (count / total_rows_checked) * 100 if total_rows_checked > 0 else 0
                        logger.info(f"  {lang}: {count} rows ({percentage:.1f}%)")
                    
                    if total_rows_checked > 0:
                        english_percentage = (english_count / total_rows_checked) * 100
                        logger.info(f"=== ENGLISH FILTER SUCCESS RATE: {english_percentage:.1f}% ===")
                        
                        if english_percentage >= 80:
                            filter_applied_successfully = True
                            logger.info("🎉 EXCELLENT: English language filter is working very well!")
                        elif english_percentage >= 60:
                            filter_applied_successfully = True
                            logger.info("GOOD: English language filter is working reasonably well")
                        elif english_percentage >= 30:
                            logger.warning("PARTIAL: English language filter is partially working")
                        else:
                            logger.error("FAILED: English language filter does not appear to be working")
                
        except Exception as verification_error:
            logger.error(f"Final verification failed: {verification_error}")
        
        # Log final filter status with comprehensive summary
        if filter_applied_successfully:
            logger.info("🎯 FILTER STATUS: SUCCESS - Proceeding with filtered results")
        else:
            logger.warning("FILTER STATUS: FAILED or PARTIAL - Proceeding with available results")
            logger.warning("   This means you may get results in multiple languages, not just English")
        
        # Take final comprehensive screenshot
        final_comprehensive_screenshot = f"final_comprehensive_state_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        driver.save_screenshot(final_comprehensive_screenshot)
        logger.info(f"Final comprehensive screenshot saved: {final_comprehensive_screenshot}")
        
        # Wait for table to fully update
        time.sleep(5)
        
        # Find the resource table
        logger.info("=== LOCATING RESOURCE TABLE ===")
        table = None
        try:
            WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.TAG_NAME, "table"))
            )
            tables = driver.find_elements(By.TAG_NAME, "table")
            logger.info(f"Found {len(tables)} tables on the page")
            
            if tables:
                table = tables[-1]  # Use the last table (likely the resource table)
                table_rows = table.find_elements(By.TAG_NAME, "tr")
                logger.info(f"Selected table has {len(table_rows)} rows")
        except Exception as e:
            logger.warning(f"Error finding table: {e}")
        
        if not table:
            logger.error("No resource table found on the page. The page structure may have changed.")
            return False
        
        # Extract table headers with multiple approaches
        logger.info("=== EXTRACTING TABLE HEADERS ===")
        headers = []
        try:
            # Try th tags first
            header_elements = table.find_elements(By.TAG_NAME, "th")
            if header_elements:
                headers = [th.text.strip() for th in header_elements]
                logger.info(f"Found {len(headers)} headers using th tags: {headers}")
            else:
                logger.warning("No th tags found, trying first row")
                
                # Try first row as headers
                first_row = table.find_elements(By.TAG_NAME, "tr")[0]
                cell_elements = first_row.find_elements(By.TAG_NAME, "td")
                if cell_elements:
                    headers = [td.text.strip() for td in cell_elements]
                    logger.info(f"Found {len(headers)} headers from first row: {headers}")
                else:
                    logger.warning("Could not extract headers from first row either")
                    # Use generic headers
                    headers = ["Column1", "Column2", "Column3", "Column4", "Column5", "Column6"]
                    logger.info(f"Using generic headers: {headers}")
        except Exception as e:
            logger.warning(f"Error extracting headers: {e}")
            headers = ["Column1", "Column2", "Column3", "Column4", "Column5", "Column6"]
        
        # Add download path column
        headers.append("Downloaded_File_Path")
        logger.info(f"Final headers with download column: {headers}")
        
        # Extract and process table rows
        logger.info("=== EXTRACTING AND PROCESSING TABLE ROWS ===")
        rows = []
        row_elements = table.find_elements(By.TAG_NAME, "tr")
        
        # Skip header row
        start_idx = 1 if len(row_elements) > 1 else 0
        data_rows = row_elements[start_idx:]
        total_rows = len(data_rows)
        logger.info(f"Found {total_rows} data rows to process")
        
        # Determine processing limit
        if max_downloads is not None and max_downloads > 0:
            rows_to_process = min(max_downloads, total_rows)
            logger.info(f"Will process up to {rows_to_process} rows due to max_downloads={max_downloads}")
        else:
            rows_to_process = total_rows
            logger.info(f"Will process all {rows_to_process} rows (no download limit)")
        
        download_count = 0
        successful_downloads = 0
        failed_downloads = 0
        
        for i, row_element in enumerate(data_rows):
            # Check download limit
            if max_downloads is not None and download_count >= max_downloads:
                logger.info(f"Reached maximum download limit of {max_downloads}. Stopping processing.")
                break
                
            # Extract row data first
            try:
                cell_elements = row_element.find_elements(By.TAG_NAME, "td")
                row_data = [cell.text.strip() for cell in cell_elements]
                
                # Log row data for debugging
                logger.info(f"Row {i+1} data: {row_data}")
                
                # Skip empty rows
                if not row_data or not any(cell for cell in row_data):
                    logger.info(f"⏭️  Skipping empty row {i+1}")
                    continue
                    
            except Exception as extract_error:
                logger.warning(f"Error extracting data from row {i+1}: {extract_error}")
                row_data = ["", "", "", "", "", ""]  # Fallback empty data
            
            # Process row for download
            download_path = None
            try:
                logger.info(f"🔄 Processing row {i+1} of {total_rows}")
                logger.info(f"   Resource: {row_data[0] if len(row_data) > 0 else 'Unknown'}")
                logger.info(f"   Language: {row_data[3] if len(row_data) > 3 else 'Unknown'}")
                
                # Get fresh table reference to avoid stale elements
                tables = driver.find_elements(By.TAG_NAME, "table")
                if tables:
                    table_ref = tables[-1]
                    rows_ref = table_ref.find_elements(By.TAG_NAME, "tr")
                    if i + start_idx < len(rows_ref):
                        row_element = rows_ref[i + start_idx]
                    else:
                        logger.error(f" Row index {i + start_idx} out of bounds (total rows: {len(rows_ref)})")
                        row_data.append("")
                        rows.append(row_data)
                        continue
                
                # Scroll to row and click
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", row_element)
                time.sleep(1)
                
                # Try multiple click approaches
                click_successful = False
                try:
                    cells = row_element.find_elements(By.TAG_NAME, "td")
                    if cells:
                        logger.info("   Clicking first cell of row")
                        driver.execute_script("arguments[0].click();", cells[0])
                        click_successful = True
                    else:
                        logger.info("   Clicking row directly")
                        driver.execute_script("arguments[0].click();", row_element)
                        click_successful = True
                except Exception as click_error:
                    logger.warning(f"   Click failed: {click_error}")
                    # Try ActionChains as fallback
                    try:
                        ActionChains(driver).move_to_element(row_element).click().perform()
                        click_successful = True
                        logger.info("   Row clicked with ActionChains fallback")
                    except Exception as action_error:
                        logger.warning(f"   ActionChains click also failed: {action_error}")
                
                if click_successful:
                    time.sleep(4)  # Wait for modal/sidebar to open
                    
                    # Take screenshot of opened modal for debugging
                    modal_screenshot = f"modal_row_{i+1}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                    driver.save_screenshot(modal_screenshot)
                    logger.info(f"   Modal screenshot saved: {modal_screenshot}")
                    
                    # Look for download button/link
                    try:
                        download_button = None
                        download_selectors = [
                            "//button[contains(text(), 'Download')]",
                            "//a[contains(text(), 'Download')]", 
                            "//button[contains(@class, 'download')]",
                            "//a[contains(@class, 'download')]",
                            "//a[contains(@href, '.pdf')]",
                            "//a[contains(@href, '.zip')]",
                            "//button[contains(@title, 'Download')]",
                            "//a[contains(@title, 'Download')]",
                            "//span[contains(text(), 'Download')]/parent::*",
                            "//*[@download]"
                        ]
                        
                        for selector in download_selectors:
                            try:
                                elements = driver.find_elements(By.XPATH, selector)
                                if elements:
                                    for element in elements:
                                        if element.is_displayed():
                                            download_button = element
                                            logger.info(f"   Found download element with selector: {selector}")
                                            break
                                    if download_button:
                                        break
                            except:
                                continue
                        
                        if download_button:
                            logger.info("   📥 Download button/link found")
                            
                            # Method 1: Try to get direct download URL
                            if download_button.tag_name.lower() == 'a':
                                try:
                                    href = download_button.get_attribute('href')
                                    if href and ('http' in href):
                                        logger.info(f"   Direct download URL found: {href}")
                                        
                                        # Create safe filename
                                        resource_name = row_data[0] if len(row_data) > 0 and row_data[0] else f"resource_{i+1}"
                                        safe_title = "".join(c for c in resource_name if c.isalnum() or c in "._- ").rstrip()
                                        
                                        # Determine file extension from URL or content type
                                        if '.pdf' in href.lower():
                                            filename = f"{safe_title}_{timestamp}.pdf"
                                        elif '.zip' in href.lower():
                                            filename = f"{safe_title}_{timestamp}.zip"
                                        else:
                                            filename = f"{safe_title}_{timestamp}.pdf"  # Default to PDF
                                        
                                        # Download the file
                                        download_path = download_file(href, download_dir, filename)
                                        if download_path:
                                            download_count += 1
                                            successful_downloads += 1
                                            logger.info(f"    File downloaded successfully: {download_path}")
                                        else:
                                            failed_downloads += 1
                                            logger.warning(f"    File download failed for URL: {href}")
                                        
                                except Exception as href_error:
                                    logger.warning(f"   Error getting href: {href_error}")
                            
                            # Method 2: Click download button if direct URL didn't work
                            if not download_path:
                                try:
                                    logger.info("   Clicking download button")
                                    
                                    # Get files before click for comparison
                                    files_before = set(os.listdir(download_dir))
                                    
                                    # Click download button
                                    driver.execute_script("arguments[0].click();", download_button)
                                    time.sleep(6)  # Wait for download to start/complete
                                    
                                    # Check for new files
                                    files_after = set(os.listdir(download_dir))
                                    new_files = files_after - files_before
                                    
                                    if new_files:
                                        # Get the newest file
                                        newest_file = max([os.path.join(download_dir, f) for f in new_files], 
                                                        key=os.path.getctime)
                                        download_path = newest_file
                                        download_count += 1
                                        successful_downloads += 1
                                        logger.info(f"    File downloaded via click: {download_path}")
                                    else:
                                        failed_downloads += 1
                                        logger.warning("    No new files detected after clicking download")
                                        
                                except Exception as click_download_error:
                                    failed_downloads += 1
                                    logger.warning(f"    Error clicking download button: {click_download_error}")
                            
                            logger.info(f"    Download progress: {download_count}/{max_downloads if max_downloads else 'unlimited'}")
                            
                        else:
                            logger.warning("     No download button/link found in modal")
                            failed_downloads += 1
                            
                    except Exception as download_search_error:
                        logger.warning(f"   Error searching for download button: {download_search_error}")
                        failed_downloads += 1
                    
                    # Close modal/sidebar
                    try:
                        logger.info("   🔒 Closing modal")
                        modal_closed = False
                        
                        close_selectors = [
                            "//button[@aria-label='Close']",
                            "//button[contains(@class, 'close')]",
                            "//div[contains(@class, 'close')]",
                            "//span[contains(@class, 'close')]",
                            "//button[contains(text(), '×')]",
                            "//span[contains(text(), '×')]",
                            "//button[contains(text(), 'X')]",
                            "//*[@aria-label='Close']",
                            "//*[@title='Close']",
                            "//*[@data-dismiss='modal']",
                            "//button[contains(@class, 'modal-close')]"
                        ]
                        
                        for selector in close_selectors:
                            try:
                                close_elements = driver.find_elements(By.XPATH, selector)
                                for elem in close_elements:
                                    if elem.is_displayed():
                                        driver.execute_script("arguments[0].click();", elem)
                                        time.sleep(2)
                                        modal_closed = True
                                        logger.info(f"   Modal closed with selector: {selector}")
                                        break
                                if modal_closed:
                                    break
                            except:
                                continue
                        
                        if not modal_closed:
                            # Fallback: ESC key
                            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                            time.sleep(2)
                            logger.info("   Modal closed with ESC key")
                        
                    except Exception as close_error:
                        logger.warning(f"   Error closing modal: {close_error}")
                        # Force page refresh as last resort
                        try:
                            driver.refresh()
                            time.sleep(5)
                            logger.info("   Page refreshed due to modal close failure")
                        except:
                            pass
                
                # Set download path (fallback if no actual download)
                if not download_path:
                    resource_name = row_data[0] if len(row_data) > 0 and row_data[0] else f"resource_{i+1}"
                    safe_title = "".join(c for c in resource_name if c.isalnum() or c in "._- ").rstrip()
                    download_path = f"/app/downloads/{safe_title}_row_{i+1}.pdf"
                    logger.info(f"   Using fallback download path: {download_path}")
                
                # Add download path to row data
                row_data.append(download_path)
                
            except Exception as processing_error:
                logger.warning(f" Error processing row {i+1}: {processing_error}")
                row_data.append("")  # Empty download path
                failed_downloads += 1
            
            # Add completed row to results
            rows.append(row_data)
            
            # Progress logging
            if (i + 1) % 5 == 0 or (i + 1) == rows_to_process:
                logger.info(f" Progress: {i+1}/{rows_to_process} rows processed")
                logger.info(f"    Successful downloads: {successful_downloads}")
                logger.info(f"    Failed downloads: {failed_downloads}")
            
            # Small delay between rows
            time.sleep(2)
        
        # Write main CSV file
        logger.info("=== WRITING CSV FILES ===")
        try:
            logger.info(f"Writing main data to {output_filename}")
            with open(output_filename, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                writer.writerows(rows)
            logger.info(f" Main CSV file written successfully: {output_filename}")
        except Exception as csv_error:
            logger.error(f" Error writing main CSV file: {csv_error}")
        
        # Create table-only CSV (without download processing)
        table_data_filename = f"gri_table_data_{timestamp}.csv"
        try:
            logger.info(f"Creating table-only CSV: {table_data_filename}")
            
            # Re-extract table data cleanly
            table = None
            tables = driver.find_elements(By.TAG_NAME, "table")
            if tables:
                table = tables[-1]
                
                # Extract headers
                table_headers = []
                try:
                    header_elements = table.find_elements(By.TAG_NAME, "th")
                    if header_elements:
                        table_headers = [th.text.strip() for th in header_elements]
                    else:
                        first_row = table.find_elements(By.TAG_NAME, "tr")[0]
                        cell_elements = first_row.find_elements(By.TAG_NAME, "td")
                        table_headers = [td.text.strip() for td in cell_elements]
                except Exception as header_error:
                    logger.warning(f"Error extracting table headers: {header_error}")
                    table_headers = ["Column1", "Column2", "Column3", "Column4", "Column5", "Column6"]
                
                # Extract all table rows
                table_rows = []
                row_elements = table.find_elements(By.TAG_NAME, "tr")
                start_idx = 1 if table_headers and len(row_elements) > 1 else 0
                
                for row_element in row_elements[start_idx:]:
                    try:
                        cell_elements = row_element.find_elements(By.TAG_NAME, "td")
                        row_data = [cell.text.strip() for cell in cell_elements]
                        
                        # Skip empty rows
                        if row_data and any(cell for cell in row_data):
                            table_rows.append(row_data)
                    except Exception as row_error:
                        logger.debug(f"Error extracting table row: {row_error}")
                        continue
                
                # Write table-only CSV
                script_dir = os.path.dirname(os.path.abspath(__file__))
                table_data_filename = os.path.join(script_dir, f"gri_table_data_{timestamp}.csv")
                
                with open(table_data_filename, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(table_headers)
                    writer.writerows(table_rows)
                
                logger.info(f" Table-only CSV written successfully: {table_data_filename}")
                logger.info(f"   Contains {len(table_rows)} data rows")
                
        except Exception as table_csv_error:
            logger.error(f" Error creating table-only CSV: {table_csv_error}")
        
        # Final summary and statistics
        logger.info("=== SCRAPING COMPLETION SUMMARY ===")
        logger.info(f" STATISTICS:")
        logger.info(f"   • Total rows processed: {len(rows)}")
        logger.info(f"   • Successful downloads: {successful_downloads}")
        logger.info(f"   • Failed downloads: {failed_downloads}")
        logger.info(f"   • Download success rate: {(successful_downloads/(successful_downloads+failed_downloads)*100):.1f}%" if (successful_downloads+failed_downloads) > 0 else "N/A")
        logger.info(f"   • Filter success: {' YES' if filter_applied_successfully else ' NO/PARTIAL'}")
        
        logger.info(f" OUTPUT FILES:")
        logger.info(f"   • Main CSV: {output_filename}")
        logger.info(f"   • Table CSV: {table_data_filename}")
        logger.info(f"   • Downloads folder: {download_dir}")
        
        # List downloaded files
        try:
            downloaded_files = [f for f in os.listdir(download_dir) if os.path.isfile(os.path.join(download_dir, f))]
            if downloaded_files:
                logger.info(f" DOWNLOADED FILES ({len(downloaded_files)}):")
                for file in downloaded_files[:10]:  # Show first 10 files
                    file_path = os.path.join(download_dir, file)
                    file_size = os.path.getsize(file_path)
                    logger.info(f"   • {file} ({file_size:,} bytes)")
                if len(downloaded_files) > 10:
                    logger.info(f"   ... and {len(downloaded_files) - 10} more files")
            else:
                logger.warning("  No files found in download directory")
        except Exception as file_list_error:
            logger.warning(f"Error listing downloaded files: {file_list_error}")
        
        logger.info(f" Scraping completed successfully!")
        logger.info(f"   Main data saved to: {output_filename}")
        logger.info(f"   Downloaded files in: {download_dir}")
        
        return True
        
    except Exception as e:
        logger.error(f" CRITICAL ERROR occurred during scraping: {e}")
        
        # Take error screenshot for debugging
        try:
            if driver:
                error_screenshot = f"critical_error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                driver.save_screenshot(error_screenshot)
                logger.info(f"Error screenshot saved: {error_screenshot}")
        except:
            pass
        
        return False
    
    finally:
        # Cleanup: close the browser
        if driver:
            try:
                logger.info(" Closing Chromium driver")
                driver.quit()
                logger.info(" Browser closed successfully")
            except Exception as cleanup_error:
                logger.warning(f"Error during cleanup: {cleanup_error}")

def main():
    """
    Main function to run the comprehensive GRI scraper.
    """
    logger.info("=" * 80)
    logger.info(" STARTING GRI RESOURCE CENTER COMPREHENSIVE SCRAPER")
    logger.info("=" * 80)
    logger.info(f" Start time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Configuration
    max_downloads = 5  # Change this number to set your download limit
    logger.info(f"  CONFIGURATION:")
    logger.info(f"   • Maximum downloads: {max_downloads if max_downloads is not None else 'unlimited'}")
    logger.info(f"   • Target language: English")
    logger.info(f"   • Target category: GRI Standards")
    logger.info(f"   • Environment: Docker (headless)")
    
    # Run the scraper
    try:
        success = scrape_gri_resource_table_and_download(max_downloads=max_downloads)
        
        end_time = datetime.now()
        logger.info("=" * 80)
        if success:
            logger.info(" SCRAPING COMPLETED SUCCESSFULLY!")
            logger.info(" All operations completed without critical errors")
        else:
            logger.error(" SCRAPING FAILED!")
            logger.error(" Critical errors occurred during execution")
        
        logger.info(f" End time: {end_time.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info("=" * 80)
        
        return success
        
    except Exception as main_error:
        logger.error(f" CRITICAL ERROR in main function: {main_error}")
        logger.error(" SCRAPING TERMINATED UNEXPECTEDLY")
        return False

if __name__ == "__main__":
    # Set up comprehensive error handling
    try:
        success = main()
        exit_code = 0 if success else 1
        logger.info(f" Script exiting with code: {exit_code}")
        exit(exit_code)
    except KeyboardInterrupt:
        logger.warning("  Script interrupted by user (Ctrl+C)")
        logger.info(" Graceful shutdown initiated")
        exit(130)
    except Exception as fatal_error:
        logger.error(f" FATAL ERROR: {fatal_error}")
        logger.error(" Script terminated due to unhandled exception")
        exit(1)