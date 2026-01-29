
import json
import time
import sys
import os

# Add src to python path for imports to work if running directly
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from utils.logger import setup_logger
from automation.browser import BrowserManager
from automation.login import login
from automation.navigation import (
    navigate_to_trade_data, 
    select_existing_query, 
    click_final_submit, 
    setup_auto_close_popup 
)
from automation.reporter import handle_reporter_modification

class SendQueryBot:
    def __init__(self, config):
        self.config = config
        self.logger = setup_logger(self.__class__.__name__)
        headless = self.config.get('automation', {}).get('headless', False)
        self.browser_manager = BrowserManager(headless=headless)
        self.start_time = None
        self.processing_times = []
        self.count = 3

    def save_undone_countries(self, query_name, undone_countries):
        """Saves each undone country as an individual JSON file in a folder."""
        try:
            folder_name = os.path.join('output', 'undone_tasks')
            if not os.path.exists(folder_name):
                os.makedirs(folder_name)
                self.logger.info(f"Created folder: {folder_name}")
            
            for iso3, country_name in undone_countries.items():
                filename = os.path.join(folder_name, f"{query_name}_{iso3}.json")
                data = {
                    "query_name": query_name,
                    "iso3": iso3,
                    "country_name": country_name,
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
                }
                with open(filename, 'w') as f:
                    json.dump(data, f, indent=4)
            
            self.logger.info(f"Saved {len(undone_countries)} individual undone task files to {folder_name}")
        except Exception as e:
            self.logger.error(f"Failed to save granular undone countries: {e}")

    def _load_done_countries(self, query_name):
        """Loads the set of processed ISO3 codes from the done file."""
        done_keys = set()
        try:
            output_file = os.path.join(os.getcwd(), 'output', 'done', f"{query_name}")
            if os.path.exists(output_file):
                with open(output_file, 'r') as f:
                    done_keys = set(line.strip() for line in f if line.strip())
        except Exception as e:
            self.logger.error(f"Failed to load done file for {query_name}: {e}")
        return done_keys

    def log_country_progress(self, query_name, key, country_idx, total_count, duration):
        """Logs statistics and ETA after completing a country."""
        self.processing_times.append(duration)
        avg_time = sum(self.processing_times) / len(self.processing_times)
        remaining = total_count - country_idx
        
        eta_seconds = avg_time * remaining
        eta_fmt = f"{int(eta_seconds // 60)}m {int(eta_seconds % 60)}s"
        
        elapsed = time.time() - self.start_time
        elapsed_fmt = f"{int(elapsed // 3600)}h {int((elapsed % 3600) // 60)}m {int(elapsed % 60)}s"

        self.logger.info(f"COMPLETED {key} for query {query_name}")
        self.logger.info(f"Duration : {duration:.2f}s | Avg: {avg_time:.2f}s")
        self.logger.info(f"ETA (Cur): {eta_fmt} | Total Elap: {elapsed_fmt}")
        self.logger.info(f"{'='*60}\n")

    def process_field_steps(self, page, query_name, key, country_name):
        """Executes the specific steps on the webpage for a single country."""
        # Step 1: Navigation
        s_nav = time.time()
        if not navigate_to_trade_data(page, self.logger):
            raise Exception("Navigation failed")
        self.logger.info(f"Step [Navigation] took: {time.time() - s_nav:.2f}s")
        
        # Step 2: Query Selection
        s_sel = time.time()
        if not select_existing_query(page, query_name, self.logger):
            raise Exception(f"Query selection failed for {query_name}")
        self.logger.info(f"Step [Query Selection] took: {time.time() - s_sel:.2f}s")
        
        # Step 3: Reporter Modification
        s_mod = time.time()
        if not handle_reporter_modification(page, query_name, self.logger, key, country_name):
            raise Exception("Reporter modification failed")
        self.logger.info(f"Step [Reporter Modification] took: {time.time() - s_mod:.2f}s")
        
        # Step 4: Final Submit
        s_sub = time.time()
        if not click_final_submit(page, self.logger):
            raise Exception("Final submit failed")
        self.logger.info(f"Step [Final Submit] took: {time.time() - s_sub:.2f}s")
        
        return True

    def process_country(self, page, query_name, key, country_name, current_idx, total_count):
        """Handles the lifecycle of processing a single country."""
        self.logger.info(f"\n{'='*60}")
        self.logger.info(f"[{query_name}] - STARTING [{current_idx}/{total_count}]: {country_name} ({key})")
        self.logger.info(f"{'-'*60}")
        
        start_ts = time.time()
        try:
            if self.process_field_steps(page, query_name, key, country_name):
                self.log_country_progress(query_name, key, current_idx, total_count, time.time() - start_ts)
                
                # Success Marker: Write to output file
                try:
                    output_dir = os.path.join(os.getcwd(), 'output', 'done')
                    os.makedirs(output_dir, exist_ok=True)
                    output_file = os.path.join(output_dir, f"{query_name}")
                    with open(output_file, 'a') as f:
                        f.write(f"{key}\n")
                    self.logger.info(f"Marked {key} as successfully finished in {output_file}")
                except Exception as e:
                    self.logger.error(f"Failed to write success marker for {key}: {e}")

                return True
        except Exception as e:
            self.logger.error(f"Error processing {key}: {e}")
            return False

    def _run_iteration(self, query_name, undone_countries, iteration, total_count):
        """Starts a browser session and processes as many countries as possible."""
        self.logger.info(f"--- Query: {query_name} | Iteration {iteration} | Remaining: {len(undone_countries)} ---")
        page = self.browser_manager.start()
        success_count_in_session = 0
        try:
            setup_auto_close_popup(page, self.logger)
            creds = self.config['credentials']
            if not login(page, creds['email'], creds['password'], self.config['urls']['login'], self.logger):
                self.logger.error("Login failed. Retrying...")
                time.sleep(1)
                return undone_countries

            for key in list(undone_countries.keys()):
                country_name = undone_countries[key]
                current_idx = total_count - len(undone_countries) + 1
                
                # Execute processing
                success = False
                try:
                    success = self.process_country(page, query_name, key, country_name, current_idx, total_count)
                except Exception as e:
                    self.logger.error(f"Critical exception during processing call: {e}")
                    success = False

                if success:
                    # SUCCESS PATH
                    self.logger.info(f"Processing success for {country_name}. Updating lists.")
                    if key in undone_countries:
                        del undone_countries[key]
                    
                    success_count_in_session += 1
                    
                    if not self.config.get('headless', False):
                        try:
                            page.wait_for_timeout(1000)
                        except: pass
                        
                    # Rate Limiting: Wait 20s every 3 successful submissions
                    if success_count_in_session > 0 and success_count_in_session % 3 == 0:
                        self.logger.info(f"[RATE LIMIT] 3 successful submissions. Pausing for 50 seconds...")
                        try:
                            page.wait_for_timeout(50000)
                        except: pass

                else:
                    # FAILURE PATH
                    self.logger.warning(f"Processing failed for {country_name} ({key}). Initiating recovery.")
                    
                    # LOGIC CHANGE: Move failed item to END of the list (Re-queue)
                    self.logger.info(f"Moving {country_name} to the end of the execution list.")
                    if key in undone_countries:
                        val = undone_countries.pop(key)
                        undone_countries[key] = val
                    
                    # Record failure
                    self._record_failure(query_name, key)
                    
                    # Reset Success Count
                    success_count_in_session = 0
                    
                    # RESTART BROWSER
                    self.logger.info("Restarting browser to ensure clean state...")
                    break # Breaks inner loop -> Stops browser -> Outer loop restarts (Re-login)

        
        except Exception as e:
            self.logger.exception(f"Unexpected error in {query_name} iteration {iteration}: {e}")
        finally:
            self.browser_manager.stop()
            
        return undone_countries

    def _record_failure(self, query_name, key):
        """Records a failed country to a file without duplicating entries."""
        output_dir = os.path.join(os.getcwd(), 'output', 'failed_items')
        try:
            os.makedirs(output_dir, exist_ok=True)
            output_file = os.path.join(output_dir, f"{query_name}_failures.txt")

            # Load existing failures to avoid duplicate entries
            existing = set()
            if os.path.exists(output_file):
                try:
                    with open(output_file, 'r') as f:
                        existing = set(line.strip() for line in f if line.strip())
                except Exception:
                    # If reading fails, proceed to attempt an append and log below
                    existing = set()

            if key not in existing:
                with open(output_file, 'a') as f:
                    f.write(f"{key}\n")
                self.logger.info(f"Recorded failure {key} in {output_file}")
            else:
                self.logger.debug(f"{key} already present in {output_file}; skipping append.")
        except Exception as e:
            self.logger.exception(f"Failed to record failure for {key} in {output_file}: {e}")

    def _check_progress(self, current_count, last_count, stagnant_iters):
        """Updates stagnation counters and returns (is_stagnant, new_last_count, new_stagnant_iters)."""
        if current_count == last_count:
            stagnant_iters += 1
        else:
            stagnant_iters = 0
            last_count = current_count
        
        is_stagnant = stagnant_iters >= 5
        return is_stagnant, last_count, stagnant_iters

    def _load_failed_countries(self, query_name):
        """Loads the set of failed ISO3 codes from the failures file."""
        failed_keys = set()
        try:
            output_file = os.path.join(os.getcwd(), 'output', 'failed_items', f"{query_name}_failures.txt")
            if os.path.exists(output_file):
                with open(output_file, 'r') as f:
                    failed_keys = set(line.strip() for line in f if line.strip())
        except Exception as e:
            self.logger.error(f"Failed to load failures file for {query_name}: {e}")
        return failed_keys

    def process_query(self, query_name):
        """Processes all countries for a specific query name using multiple iterations if needed."""
        # Setup file logging for this query
        log_path = os.path.join('logs', f"{query_name}.log")
        self.logger = setup_logger(self.__class__.__name__, log_file=log_path)
        
        self.logger.info(f"\n{'#'*80}")
        self.logger.info(f"### PROCESSING QUERY: {query_name}")
        self.logger.info(f"### LOGGING TO: {log_path}")
        self.logger.info(f"{'#'*80}\n")

        undone_countries = self.config['iso3_to_country'].copy()
        
        # --- Resumption Logic ---
        done_keys = self._load_done_countries(query_name)
        if done_keys:
            initial_count = len(undone_countries)
            # Filter out processed countries
            keys_to_remove = [k for k in undone_countries if k in done_keys]
            for k in keys_to_remove:
                del undone_countries[k]
            
            skipped_count = initial_count - len(undone_countries)
            self.logger.info(f"[RESUME] Found {len(done_keys)} completed items in output/done/{query_name}.")
            self.logger.info(f"[RESUME] Skipped {skipped_count} countries. Remaining: {len(undone_countries)}.")
        # ------------------------

        # --- Re-Queue Failures Logic ---
        failed_keys = self._load_failed_countries(query_name)
        if failed_keys:
            requeued_count = 0
            # Move failed items to the end of the dictionary
            # Iterating over a copy of keys to avoid modification issues, 
            # though popping/inserting affects order
            for k in list(undone_countries.keys()):
                if k in failed_keys:
                    val = undone_countries.pop(k)
                    undone_countries[k] = val # Re-insert at end
                    requeued_count += 1
            if requeued_count > 0:
                self.logger.info(f"[RE-QUEUE] Moved {requeued_count} previously failed countries to the end of the execution list.")
        # -------------------------------

        total_count = len(undone_countries)
        last_undone_count = total_count
        stagnant_iters = 0
        iteration = 1
        self.processing_times = [] 
        index = 3
        while undone_countries:
            # if index%3 == 0:
            #     time.sleep(3)
            index += 1
            undone_countries = self._run_iteration(query_name, undone_countries, iteration, total_count)
            
            is_stagnant, last_undone_count, stagnant_iters = self._check_progress(
                len(undone_countries), last_undone_count, stagnant_iters
            )
            
            if is_stagnant:
                self.logger.error(f"Stagnation detected for query {query_name}. Aborting this query.")
                break
                
            iteration += 1

        if len(undone_countries) == 0:
            self.logger.info(f"All countries processed successfully for query {query_name}!")
        else:
            self.logger.warning(f"Query {query_name} finished with {len(undone_countries)} undone countries.")
            self.save_undone_countries(query_name, undone_countries)
        
        return len(undone_countries) == 0

    def run(self):
        self.start_time = time.time()
        self.logger.info("Starting SendQueryBot execution...")
        
        query_names = self.config['credentials'].get('query_name', [])
        if isinstance(query_names, str):
            query_names = [query_names]
        
        self.logger.info(f"Sequential run for queries: {query_names}")
        
        for query_name in query_names:
            if not self.process_query(query_name):
                self.logger.warning(f"Query {query_name} did not complete fully.")
        
        self.logger.info(f"Total time consumed: {time.time() - self.start_time:.2f} seconds.")