from automation.navigation import setup_auto_close_popup
from automation.navigation import ensure_popup_closed

def handle_reporter_modification(page, query_name, logger, country_code, country_name):
    """
    Handles the modification of the Reporter tab to select a specific country.
    """
    logger.info(f"Modifying Reporter for country code: {country_code}")
    
    # Check for "Modify" link in the Reporter section
    modify_link = page.locator('#divRptrmodify a')
    
    ensure_popup_closed(page, logger) # Check before interacting
    
    try:
        # Wait for modify link to be visible (max 10s)
        # This handles cases where the page takes a moment to settle after potential popup closure
        modify_link.wait_for(state='visible', timeout=5000)
    except:
        logger.warning("Modify link wait timed out. proceeding to check visibility...")
        return False
    if modify_link.is_visible():
        logger.info(f"Clicking 'Modify' for Reporters...")
        
        # Setup dialog handler for the 'Are you sure' alert WITS often throws
        def handle_dialog(dialog):
            logger.info(f"Alert detected: {dialog.message}. Clicking OK.")
            dialog.accept()
        
        page.on("dialog", handle_dialog)
        
        # Click the link
        modify_link.click()
        
        # Wait for the WITS RadWindow to appear
        page.wait_for_load_state('networkidle')
        #page.wait_for_timeout(500)
        
        ensure_popup_closed(page, logger) # Check after modal opens

        # Cleanup dialog handler
        page.remove_listener("dialog", handle_dialog)
        
        # ---------------------------------------------------------
        # MODAL HANDLING (Country List / New Query)
        # ---------------------------------------------------------
        modal_content = page.locator('.rwWindowContent')
        if modal_content.is_visible():
            title_node = page.locator('.rwTitleRow')
            title = title_node.text_content().strip() if title_node.count() > 0 else "Unknown Modal"
            logger.info(f"Modal detected: {title}")
            
            if "Country List" in title:
                iframe = page.frame_locator('iframe[src*="CountryList.aspx"]')
                
                logger.info("Clearing existing selections...")
                try:
                    iframe.locator('a.clearall, input[value="Clear All"]').click()
                except Exception as e:
                    logger.error(f"Failed to clear existing selections: {e}")
                    return False
                page.wait_for_timeout(300)
                
                logger.info("Opening ISO3 input area...")
                img_lookup = iframe.locator('img#Img1, img[title="Find Country"]')
                if img_lookup.count() > 0:
                    img_lookup.first.click()
                    page.wait_for_timeout(300)
                else:
                    logger.error("ISO3 input area not found.")
                    return False
                
                logger.info(f"Entering ISO3: {country_code}")
                iframe.locator('textarea#txtCntry').fill(country_code)
                iframe.locator('input#btnCntryCode').click()
                page.wait_for_timeout(1000) # Wait for add to process
                
                # --- VERIFICATION LOGIC ---
                expected_id = f"{country_name} -- {country_code}"
                logger.info(f"Verifying selection for {country_name} ({country_code})... looking for id='{expected_id}'")
                
                verified = False
                try:
                    # 1. Exact ID Match (Primary)
                    selected_item = iframe.locator(f"li.list-item[id='{expected_id}']")
                    if selected_item.count() > 0 and selected_item.is_visible():
                         verified = True
                         logger.info(f"Verification successful: Found ID '{expected_id}' in selected list.")
                    
                    # 2. Fallback: Text Match (for special chars like 'Åland')
                    if not verified:
                         logger.info("   [VERIFY] ID match failed. Trying Text name match...")
                         # Try matching just the name part carefully
                         fallback_name = iframe.locator(f"li.list-item:has-text('{country_name}')")
                         if fallback_name.count() > 0 and fallback_name.first.is_visible():
                              verified = True
                              logger.info(f"Verification successful (Text Match): Found item containing '{country_name}' in selected list.")

                    # 3. Fallback: ISO Code Match (Robust for encoding issues)
                    if not verified:
                         logger.info("   [VERIFY] Name match failed. Trying ISO code match...")
                         # Look for " -- ISO" pattern which is standard
                         iso_pattern = f" -- {country_code}"
                         fallback_iso = iframe.locator(f"li.list-item:has-text('{iso_pattern}')")
                         if fallback_iso.count() > 0 and fallback_iso.first.is_visible():
                              verified = True
                              logger.info(f"Verification successful (ISO Match): Found item containing '{iso_pattern}' in selected list.")

                except Exception as e:
                    logger.warning(f"Verification logic error: {e}")

                if not verified:
                    logger.error(f"Verification FAILED: '{expected_id}' (or ISO '{country_code}') could not be verified as selected.")
                    
                    # DEBUG: Dump all visible list items to see what is actually there
                    try:
                        visible_items = iframe.locator('li.list-item').all_inner_texts()
                        logger.info(f"DEBUG: Visible items in list ({len(visible_items)}): {visible_items}")
                    except Exception as e:
                        logger.error(f"Failed to dump visible items: {e}")

                    
                    # USER REQUEST: Click Cancel in iframe to close modal if verification fails
                    try:
                        logger.info("Clicking Cancel to close modal after verification failure...")
                        cancel_btn = iframe.locator('input[value="Cancel"], input#CountryList1_btnCancel')
                        if cancel_btn.count() > 0 and cancel_btn.is_visible():
                            cancel_btn.click()
                            page.wait_for_timeout(1000) # Wait for modal to close
                    except Exception as e:
                        logger.warning(f"Failed to click Cancel button: {e}")
                        
                    return False
                
                # --------------------------
                
                # --------------------------

                logger.info("Finalizing Country Selection...")
                proceed_btn = iframe.locator('input#CountryList1_btnProcess')
                if proceed_btn.count() > 0:
                    proceed_btn.click()
                    page.wait_for_load_state('networkidle')
                    return True
                return False

            elif "New Query" in title:
                # Handle query naming modal if required
                logger.info("New Query modal handling...")
                for frame in page.frames:
                    target_input = frame.locator('input[type="text"]:enabled:visible').first
                    if target_input.count() > 0:
                        target_input.fill(query_name)
                        save_btn = frame.locator('input[value="Save"], button:has-text("Save")').first
                        if save_btn.count() > 0:
                             save_btn.click()
                             break
                page.wait_for_load_state('networkidle')
        
        return True
    else:
        logger.error("Modify link not found or obscured.")
        try:
             page.screenshot(path='modify_link_error.png')
        except: pass
        return False