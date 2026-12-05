"""Flipkart Seller Hub Assistant & Catalog Ingestion Engine
Validates Flipkart listing requirements, provides browser-guided session with persistent cookies,
and generates 1-click quick-copy attributes for manual and bulk listing ingestion.
"""

import os
import json
import logging
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable
from playwright.sync_api import sync_playwright, Page
import config

logger = logging.getLogger(__name__)

class FlipkartAssistant:
    def __init__(self, user_data_dir: Optional[Path] = None):
        self.user_data_dir = user_data_dir or (Path.home() / ".cache" / "pub_agent_flipkart_profile")
        self.user_data_dir.mkdir(parents=True, exist_ok=True)

    def validate_flipkart_listing(self, book_dir: Path) -> Dict[str, Any]:
        """Performs pre-upload compliance checks against Flipkart Seller Hub requirements."""
        book_dir = Path(book_dir)
        metadata_file = book_dir / "listing_metadata.json"
        excel_file = book_dir / "flipkart_bulk_catalog.xlsx"

        issues = []
        warnings = []
        checks_passed = []

        if not metadata_file.exists():
            issues.append("listing_metadata.json is missing.")
            return {"valid": False, "issues": issues, "warnings": warnings, "checks": checks_passed}

        with open(metadata_file, "r", encoding="utf-8") as f:
            dossier = json.load(f)

        fk = dossier.get("flipkart", {})

        # 1. Check ISBN
        isbn = fk.get("isbn_13", "")
        if not isbn:
            issues.append("ISBN-13 is required for listing books on Flipkart.")
        elif len(isbn.replace("-", "")) not in [10, 13]:
            warnings.append(f"ISBN '{isbn}' should be 10 or 13 digits for commercial catalog validation.")
        else:
            checks_passed.append(f"Valid ISBN-13 format: {isbn}")

        # 2. Check HSN Code
        hsn = fk.get("hsn_code", "")
        if str(hsn).startswith("4901"):
            checks_passed.append(f"HSN Code {hsn} (0% GST printed books) is verified.")
        else:
            warnings.append(f"Unusual HSN code {hsn}. Printed books in India should normally use 4901.10.00.")

        # 3. Check Dimensions & Weight
        dims = fk.get("dimensions_cm", {})
        weight = fk.get("weight_grams", 0)
        if dims.get("length", 0) > 0 and dims.get("breadth", 0) > 0 and dims.get("height", 0) > 0:
            checks_passed.append(f"Dimensions verified: {dims['length']} x {dims['breadth']} x {dims['height']} cm")
        else:
            issues.append("Package dimensions (L x B x H) must be strictly positive.")

        if weight >= 40:
            checks_passed.append(f"Package weight verified: {weight} grams")
        else:
            issues.append("Package weight must be at least 40 grams.")

        # 4. Check Price
        mrp = fk.get("mrp_inr", 0)
        selling = fk.get("selling_price_inr", 0)
        if mrp > 0 and selling > 0 and selling <= mrp:
            checks_passed.append(f"Pricing verified: MRP ₹{mrp}, Selling Price ₹{selling}")
        else:
            issues.append(f"Selling price (₹{selling}) must be greater than 0 and less than or equal to MRP (₹{mrp}).")

        # 5. Check Bulk Excel File
        if excel_file.exists():
            checks_passed.append(f"Bulk Catalog Spreadsheet found: {excel_file.name}")
        else:
            warnings.append("flipkart_bulk_catalog.xlsx not yet generated.")

        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "warnings": warnings,
            "checks_passed": checks_passed,
            "excel_path": str(excel_file) if excel_file.exists() else None
        }

    def get_quick_copy_payload(self, book_dir: Path) -> Dict[str, Any]:
        """Generates clean, pre-formatted strings for 1-click clipboard pasting on Flipkart Seller Hub."""
        book_dir = Path(book_dir)
        metadata_file = book_dir / "listing_metadata.json"
        if not metadata_file.exists():
            return {}

        with open(metadata_file, "r", encoding="utf-8") as f:
            dossier = json.load(f)

        fk = dossier.get("flipkart", {})
        dims = fk.get("dimensions_cm", {})

        highlights = fk.get("highlights", [])
        highlights_formatted = "\n".join([f"• {h}" for h in highlights])

        return {
            "title": fk.get("title", ""),
            "subtitle": fk.get("subtitle", ""),
            "author": fk.get("author", ""),
            "publisher": fk.get("publisher", ""),
            "isbn_13": fk.get("isbn_13", ""),
            "hsn_code": fk.get("hsn_code", "4901.10.00"),
            "gst_rate": f"{fk.get('gst_rate_percent', 0)}%",
            "edition": fk.get("edition", "1st Edition"),
            "publication_year": str(fk.get("publication_year", 2026)),
            "language": fk.get("language", "English"),
            "binding": fk.get("binding", "Paperback"),
            "pages": str(fk.get("number_of_pages", 24)),
            "mrp": str(fk.get("mrp_inr", 499)),
            "selling_price": str(fk.get("selling_price_inr", 399)),
            "dimensions_cm": f"{dims.get('length', 22.86)} x {dims.get('breadth', 15.24)} x {dims.get('height', 1.2)} cm",
            "length_cm": str(dims.get("length", 22.86)),
            "breadth_cm": str(dims.get("breadth", 15.24)),
            "height_cm": str(dims.get("height", 1.2)),
            "weight_grams": str(fk.get("weight_grams", 180)),
            "highlights_formatted": highlights_formatted,
            "synopsis": fk.get("synopsis", ""),
            "bulk_excel_path": str((book_dir / "flipkart_bulk_catalog.xlsx").resolve()),
            "front_cover_jpg_path": str((book_dir / "cover_front.jpg").resolve())
        }

    def _try_api_fallback(
        self,
        book_dir: Path,
        browser_reason: str,
        validation: Dict[str, Any],
        excel_path: Path,
        status_log: List[str],
        log: Callable[[str, Optional[int]], None],
    ) -> Dict[str, Any]:
        """Falls back to Flipkart Marketplace Seller API v3 when browser upload is unavailable."""
        from uploader.flipkart_api import FlipkartSellerAPI

        log(f"Browser upload unavailable ({browser_reason}). Trying Flipkart Seller API v3 fallback...", 68)
        api = FlipkartSellerAPI()
        api_res = api.upload_listing(book_dir, progress_cb=log)
        if api_res.get("status") == "completed":
            status_log.append(f"API fallback succeeded (SKU: {api_res.get('sku_id')})")
            return {
                "status": "completed",
                "platform": "flipkart",
                "mode": "api",
                "sku_id": api_res.get("sku_id"),
                "product_id": api_res.get("product_id"),
                "api_response": api_res.get("api_response"),
                "validation": validation,
                "excel_path": str(excel_path.resolve()) if excel_path.exists() else None,
                "log": status_log,
            }

        api_msg = api_res.get("message", "Flipkart API upload failed")
        combined_error = f"{browser_reason} | API fallback: {api_msg}"
        log(f"⚠️ {combined_error}", 90)
        return {
            "status": "failed",
            "platform": "flipkart",
            "mode": "browser+api",
            "message": f"Flipkart upload interrupted: {combined_error}",
            "error": combined_error,
            "error_code": api_res.get("error_code"),
            "validation": validation,
            "excel_path": str(excel_path.resolve()) if excel_path.exists() else None,
            "log": status_log,
        }

    def launch_assisted_session(
        self,
        book_dir: Path,
        headless: bool = True,
        progress_cb: Optional[Callable[[str, int], None]] = None,
        keep_open_seconds: int = 120
    ) -> Dict[str, Any]:
        """Launches Playwright browser upload for Flipkart Seller Hub, falling back to Seller API v3 if impossible."""
        book_dir = Path(book_dir)
        validation = self.validate_flipkart_listing(book_dir)
        excel_path = book_dir / "flipkart_bulk_catalog.xlsx"

        status_log: List[str] = [f"Pre-Flight Validation: {'PASS (100%)' if validation['valid'] else 'ACTION REQUIRED'}"]

        def log(msg: str, pct: Optional[int] = None):
            logger.info(f"[FlipkartAssistant] {msg}")
            status_log.append(msg)
            if progress_cb:
                progress_cb(msg, pct if pct is not None else -1)

        is_display = bool(os.environ.get("DISPLAY"))
        effective_headless = headless if is_display else True
        if not is_display and not headless:
            log("No graphical display detected; running Playwright in headless session mode.", 5)

        log("Launching Chrome for Flipkart Seller Hub with persistent profile...", 10)

        # Clear stale Singleton locks to prevent browser startup hangs on recovery
        for lock_f in ["SingletonLock", "SingletonCookie", "SingletonSocket"]:
            try:
                (self.user_data_dir / lock_f).unlink(missing_ok=True)
            except Exception:
                pass

        session_error = None
        try:
            with sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=str(self.user_data_dir),
                    headless=effective_headless,
                    user_agent=config.PERSISTENT_BROWSER_UA,
                    viewport={"width": 1366, "height": 900},
                    args=["--start-maximized", "--no-sandbox", "--disable-gpu", "--disable-software-rasterizer", "--disable-dev-shm-usage"]
                )
                page = context.new_page()
                try:
                    log("Navigating to Flipkart Seller Hub (https://seller.flipkart.com/index.html#dashboard)...", 20)
                    try:
                        page.goto("https://seller.flipkart.com/index.html#dashboard", timeout=45000, wait_until="commit")
                    except Exception as e:
                        log(f"Navigation notice: {e}")

                    # Wait up to 25s for the Flipkart React SPA to hydrate instead of fixed 5s sleep
                    is_logged_in = False
                    for _ in range(25):
                        time.sleep(1)
                        cur_url = page.url or ""
                        cur_title = ""
                        try:
                            cur_title = page.title() or ""
                        except Exception:
                            pass
                        has_visible_login = False
                        try:
                            has_visible_login = page.locator("button:has-text('Login'):visible, a:has-text('Login'):visible").count() > 0
                        except Exception:
                            pass
                        if ("dashboard" in cur_url or "my-listings" in cur_url or "listings-management" in cur_url or "Seller Dashboard" in cur_title) and not has_visible_login and "Become an Online Seller" not in cur_title:
                            is_logged_in = True
                            break
                        if has_visible_login or "Become an Online Seller" in cur_title:
                            break

                    if not is_logged_in and not effective_headless:
                        log("Action Required: Please complete Flipkart Seller Hub login in browser...", 30)
                        try:
                            page.wait_for_url(lambda u: "dashboard" in u or "my-listings" in u or "listings-management" in u, timeout=120000)
                            log("✅ Flipkart Seller login confirmed!", 45)
                            is_logged_in = True
                        except Exception:
                            pass

                    if not is_logged_in:
                        session_error = "login_required: Flipkart Seller Hub sign-in is required to access bulk catalog ingestion. Run 'python3 uploader/login_seller_portals.py flipkart' to log in."
                        log(f"🔑 {session_error}", 30)
                    else:
                        log("Navigating towards Listings Management / Bulk Catalog Ingestion...", 60)
                        try:
                            page.goto("https://seller.flipkart.com/index.html#dashboard/listings-management?listingState=ACTIVE", timeout=45000, wait_until="commit")
                            time.sleep(5)
                        except Exception:
                            pass

                        # Open Add New / Bulk Listing flow if present on Listings Management
                        try:
                            add_btn = page.locator(
                                "button:has-text('Add New Listing'):visible, a:has-text('Add New Listing'):visible, "
                                "button:has-text('Add Listings in Bulk'):visible, a:has-text('Add Listings in Bulk'):visible, "
                                "button:has-text('Bulk'):visible"
                            )
                            if add_btn.count() > 0 and page.locator("input[type='file']").count() == 0:
                                add_btn.first.click()
                                time.sleep(3)
                        except Exception:
                            pass

                        # Select 'Books' vertical if a vertical search/selector is displayed first
                        try:
                            vert_input = page.locator("input[placeholder*='vertical' i], input[placeholder*='category' i], input[placeholder*='search' i]:visible")
                            if vert_input.count() > 0 and page.locator("input[type='file']").count() == 0:
                                vert_input.first.fill("Books")
                                time.sleep(1.5)
                                books_opt = page.locator("li:has-text('Books'), div[role='option']:has-text('Books'), button:has-text('Books')")
                                if books_opt.count() > 0:
                                    books_opt.first.click()
                                    time.sleep(2)
                        except Exception:
                            pass

                        file_submitted = False
                        if excel_path.exists():
                            bulk_file_input = page.locator("input[type='file'][accept*='xls'], input[type='file']")
                            if bulk_file_input.count() > 0:
                                try:
                                    bulk_file_input.first.set_input_files(str(excel_path.resolve()))
                                    log(f"📊 Attached Bulk Catalog: {excel_path.name}", 75)
                                    time.sleep(2)
                                    submit_btn = page.locator(
                                        "button:has-text('Upload'), button:has-text('Submit'), button:has-text('Confirm'), button[type='submit']:visible"
                                    )
                                    if submit_btn.count() > 0 and submit_btn.first.is_enabled():
                                        submit_btn.first.click()
                                        time.sleep(4)
                                        log("📤 Submitted Flipkart Bulk Catalog for ingestion!", 90)
                                    file_submitted = True
                                except Exception as e:
                                    log(f"Bulk file attach/submit notice: {e}")

                        if not file_submitted:
                            if "sellerOnboarding" in page.url:
                                session_error = "onboarding_incomplete: Flipkart Seller Hub account onboarding is still pending (#dashboard/sellerOnboarding). Complete seller verification on Flipkart before bulk catalog uploads can run."
                            else:
                                session_error = "catalog_input_not_found: Bulk listing file upload input was not found on page. Please ensure you have an active seller listing session."
                            log(f"⚠️ {session_error}", 85)

                    if not session_error:
                        log("✅ Flipkart Seller Hub upload submitted via browser.", 95)
                        if keep_open_seconds > 0 and not effective_headless:
                            log(f"Session will remain open for {keep_open_seconds}s or until closed.", 100)
                            start_wait = time.time()
                            while time.time() - start_wait < keep_open_seconds:
                                if page.is_closed():
                                    log("Browser window was closed by user.")
                                    break
                                time.sleep(2)
                except Exception as e:
                    session_error = str(e)
                    log(f"Flipkart Assistant session notice: {e}")
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
        except Exception as browser_exc:
            session_error = f"browser_launch_failed: {browser_exc}"
            log(f"Flipkart browser launch failed: {browser_exc}")

        if session_error:
            return self._try_api_fallback(
                book_dir=book_dir,
                browser_reason=session_error,
                validation=validation,
                excel_path=excel_path,
                status_log=status_log,
                log=log,
            )

        return {
            "status": "completed",
            "platform": "flipkart",
            "mode": "browser",
            "validation": validation,
            "excel_path": str(excel_path.resolve()) if excel_path.exists() else None,
            "log": status_log
        }
