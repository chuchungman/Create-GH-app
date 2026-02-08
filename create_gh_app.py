#!/usr/bin/env python3
"""
GitHub App Creation Automation Script
Uses Playwright for browser automation and a local HTTP server for OAuth callback handling.
"""

import asyncio
import json
import logging
import os
import sys
from argparse import ArgumentParser
from pathlib import Path
from typing import Dict, Optional, Any
from urllib.parse import parse_qs, urlparse

import httpx
from aiohttp import web
from playwright.async_api import async_playwright, Browser, Page, TimeoutError as PlaywrightTimeout

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class CallbackServer:
    """Lightweight HTTP server to capture OAuth callback code."""

    def __init__(self, host: str = 'localhost', port: int = 3000):
        self.host = host
        self.port = port
        self.app = web.Application()
        self.runner: Optional[web.AppRunner] = None
        self.code: Optional[str] = None
        self.code_received = asyncio.Event()

        # Setup routes
        self.app.router.add_get('/callback', self.handle_callback)

    async def handle_callback(self, request: web.Request) -> web.Response:
        """Handle the OAuth callback and extract the code parameter."""
        try:
            query_params = request.query
            code = query_params.get('code')

            if code:
                self.code = code
                logger.info(f"✓ Received callback code: {code[:10]}...")
                self.code_received.set()

                return web.Response(
                    text="<h1>Success!</h1><p>GitHub App creation initiated. You can close this window.</p>",
                    content_type='text/html'
                )
            else:
                logger.error("Callback received without code parameter")
                return web.Response(text="Error: No code parameter received", status=400)

        except Exception as e:
            logger.error(f"Error handling callback: {e}")
            return web.Response(text=f"Error: {str(e)}", status=500)

    async def start(self):
        """Start the HTTP server."""
        try:
            self.runner = web.AppRunner(self.app)
            await self.runner.setup()
            site = web.TCPSite(self.runner, self.host, self.port)
            await site.start()
            logger.info(f"✓ Callback server started on http://{self.host}:{self.port}")
        except OSError as e:
            if "Address already in use" in str(e):
                logger.error(f"Port {self.port} is already in use. Please stop the conflicting service.")
                raise RuntimeError(f"Port {self.port} is busy") from e
            raise

    async def stop(self):
        """Stop the HTTP server."""
        if self.runner:
            await self.runner.cleanup()
            logger.info("✓ Callback server stopped")

    async def wait_for_code(self, timeout: int = 300):
        """Wait for the callback code with timeout."""
        try:
            await asyncio.wait_for(self.code_received.wait(), timeout=timeout)
            return self.code
        except asyncio.TimeoutError:
            logger.error(f"Timeout waiting for callback (waited {timeout}s)")
            raise


class GitHubAppCreator:
    """Automates GitHub App creation using Playwright and the Manifest Flow."""

    def __init__(
        self,
        username: str,
        password: str,
        config: Dict[str, Any],
        app_name: str,
        gh_org: Optional[str] = None,
        enterprise_url: Optional[str] = None,
        callback_port: int = 3000,
        debug: bool = False
    ):
        self.username = username
        self.password = password
        self.config = config
        self.app_name = app_name
        self.gh_org = gh_org
        self.enterprise_url = enterprise_url
        self.callback_port = callback_port
        self.debug = debug

        # Set base URL based on enterprise or public GitHub
        if enterprise_url:
            self.base_url = enterprise_url.rstrip('/')
            self.api_url = f"{self.base_url}/api/v3"
        else:
            self.base_url = "https://github.com"
            self.api_url = "https://api.github.com"

        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None

    def build_manifest(self) -> Dict[str, Any]:
        """Build the GitHub App manifest from configuration."""
        # Build app homepage URL
        app_slug = self.app_name.lower().replace(" ", "-")
        if self.gh_org:
            app_url = f"{self.base_url}/organizations/{self.gh_org}/settings/apps/{app_slug}"
        else:
            app_url = f"{self.base_url}/settings/apps/{app_slug}"

        manifest = {
            "name": self.app_name,
            "url": app_url,
            "hook_attributes": {
                "url": self.config.get("webhook_url", "https://example.com/webhook")
            },
            "redirect_url": f"http://localhost:{self.callback_port}/callback",
            "public": self.config.get("public", False),
            "default_permissions": self.config.get("default_permissions", {}),
            "default_events": self.config.get("default_events", [])
        }

        # Add optional fields if present in config
        if "description" in self.config:
            manifest["description"] = self.config["description"]

        logger.info(f"✓ Built manifest for app: {self.app_name}")
        if self.gh_org:
            logger.info(f"  Organization: {self.gh_org}")
        logger.info(f"  Homepage URL: {app_url}")

        return manifest

    async def login_to_github(self):
        """Authenticate with GitHub using credentials."""
        logger.info("Attempting to log in to GitHub...")

        try:
            # Navigate to login page - use 'load' instead of 'networkidle'
            await self.page.goto(f"{self.base_url}/login", wait_until="load")
            await asyncio.sleep(1)

            # Fill in login form
            logger.info("Filling in login credentials...")
            await self.page.fill('input[name="login"]', self.username)
            await self.page.fill('input[name="password"]', self.password)

            # Submit form
            logger.info("Submitting login form...")
            await self.page.click('input[type="submit"][name="commit"]')

            # Wait for navigation
            await self.page.wait_for_load_state("load")
            await asyncio.sleep(2)

            # Check current URL
            current_url = self.page.url
            logger.info(f"After login, current URL: {current_url}")

            if self.debug:
                await self.page.screenshot(path="debug_after_login.png")
                logger.info("Screenshot saved: debug_after_login.png")

            # Check for 2FA page
            if "/sessions/two-factor" in current_url:
                logger.error("❌ 2FA detected. This script does not support 2FA authentication.")
                raise RuntimeError("2FA not supported")

            # Check if login failed
            if "/login" in current_url:
                logger.error("❌ Login failed. Please check your credentials.")
                raise RuntimeError("Login failed")

            # Verify login
            try:
                await self.page.wait_for_selector('img[alt*="@"], summary[aria-label*="View profile"]', timeout=5000)
                logger.info("✓ Successfully logged in to GitHub")
            except:
                logger.warning("Could not verify login by avatar, but URL changed - proceeding...")

        except PlaywrightTimeout as e:
            logger.error(f"❌ Timeout during login: {e}")
            if self.debug:
                await self.page.screenshot(path="debug_login_timeout.png")
            raise RuntimeError("Login timeout") from e

    async def create_app_from_manifest(self, manifest: Dict[str, Any]) -> str:
        """Submit manifest and create GitHub App."""
        logger.info("Submitting manifest to GitHub...")

        try:
            # Determine the correct URL based on org
            if self.gh_org:
                new_app_url = f"{self.base_url}/organizations/{self.gh_org}/settings/apps/new"
                logger.info(f"Creating app for organization: {self.gh_org}")
            else:
                new_app_url = f"{self.base_url}/settings/apps/new"
                logger.info("Creating app for personal account")

            manifest_json = json.dumps(manifest)

            logger.info(f"Navigating to: {new_app_url}")
            await self.page.goto(new_app_url, wait_until="load")
            await asyncio.sleep(1)

            if self.debug:
                await self.page.screenshot(path="debug_before_manifest.png")

            # Submit the manifest
            logger.info("Submitting manifest via form...")
            await self.page.evaluate(f"""
                const form = document.createElement('form');
                form.method = 'POST';
                form.action = '{new_app_url}';

                const input = document.createElement('input');
                input.type = 'hidden';
                input.name = 'manifest';
                input.value = {json.dumps(manifest_json)};

                form.appendChild(input);
                document.body.appendChild(form);
                form.submit();
            """)

            # Wait for page load
            await self.page.wait_for_load_state("load")
            await asyncio.sleep(2)

            current_url = self.page.url
            logger.info(f"Current URL after manifest submission: {current_url}")

            if self.debug:
                await self.page.screenshot(path="debug_after_manifest.png")

            # Check if already redirected
            if "localhost" in current_url and "code=" in current_url:
                logger.info("✓ Already redirected to callback URL")
                return

            # Look for confirmation button
            logger.info("Looking for confirmation button...")

            button_selectors = [
                'button:has-text("Create GitHub App")',
                'button:has-text("Create GitHub App from manifest")',
                'button[type="submit"]:has-text("Create")',
                'input[type="submit"][value*="Create"]',
                'button.btn-primary:has-text("Create")',
                'input[type="submit"].btn-primary',
                'button[type="submit"]',
                'input[type="submit"]'
            ]

            button_clicked = False
            for selector in button_selectors:
                try:
                    count = await self.page.locator(selector).count()
                    if count > 0:
                        logger.info(f"Found button with selector: {selector}")
                        await self.page.locator(selector).first.click(timeout=5000)
                        button_clicked = True
                        logger.info("✓ Clicked button")

                        await self.page.wait_for_load_state("load")
                        await asyncio.sleep(2)

                        if self.debug:
                            await self.page.screenshot(path="debug_after_button_click.png")

                        break
                except Exception as e:
                    if self.debug:
                        logger.debug(f"Selector {selector} failed: {e}")
                    continue

            if not button_clicked:
                logger.warning("⚠️  No button clicked - checking if redirect happened anyway")

            # Check for redirect
            current_url = self.page.url
            logger.info(f"Current URL: {current_url}")

            if "localhost" in current_url and "code=" in current_url:
                logger.info("✓ Successfully redirected to callback URL")
                return

            # Wait for redirect
            if "localhost" not in current_url:
                logger.info(f"Waiting for redirect to http://localhost:{self.callback_port}/callback...")

                try:
                    await self.page.wait_for_function(
                        f'window.location.href.includes("localhost:{self.callback_port}")',
                        timeout=60000
                    )
                    logger.info("✓ Redirected to callback URL")

                except PlaywrightTimeout:
                    logger.error("❌ Timeout waiting for redirect to callback")
                    logger.error(f"Final URL: {self.page.url}")

                    if self.debug:
                        await self.page.screenshot(path="debug_redirect_timeout.png")
                        content = await self.page.content()
                        with open("debug_page_content.html", "w", encoding="utf-8") as f:
                            f.write(content)

                    raise RuntimeError("No redirect to callback URL. Check debug screenshots.")

        except Exception as e:
            logger.error(f"❌ Error creating app from manifest: {e}")
            raise

    async def convert_code_to_credentials(self, code: str) -> Dict[str, Any]:
        """Exchange the callback code for app credentials."""
        logger.info("Converting code to credentials...")

        url = f"{self.api_url}/app-manifests/{code}/conversions"

        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(url, timeout=30.0)
                response.raise_for_status()

                credentials = response.json()
                logger.info("✓ Successfully retrieved app credentials")

                return credentials

            except httpx.HTTPError as e:
                logger.error(f"❌ Failed to convert code: {e}")
                if hasattr(e, 'response') and e.response:
                    logger.error(f"Response: {e.response.text}")
                raise

    async def run(self) -> Dict[str, Any]:
        """Execute the complete app creation workflow."""
        server = CallbackServer(port=self.callback_port)

        try:
            # Start callback server
            await server.start()

            # Build manifest
            manifest = self.build_manifest()

            # Launch browser
            async with async_playwright() as p:
                logger.info("Launching browser...")

                self.browser = await p.chromium.launch(
                    headless=not self.debug,
                    args=[
                        '--no-sandbox',
                        '--disable-setuid-sandbox',
                        '--disable-dev-shm-usage',
                        '--disable-gpu'
                    ]
                )

                context = await self.browser.new_context(
                    viewport={'width': 1280, 'height': 720},
                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
                )

                self.page = await context.new_page()

                if self.debug:
                    self.page.on("console", lambda msg: logger.debug(f"Browser: {msg.text}"))

                # Login
                await self.login_to_github()

                # Create app
                await self.create_app_from_manifest(manifest)

                # Wait for callback code
                logger.info("Waiting for callback code...")
                code = await server.wait_for_code(timeout=120)

                if not code:
                    raise RuntimeError("Failed to receive callback code")

                # Convert code to credentials
                credentials = await self.convert_code_to_credentials(code)

                await self.browser.close()

                return credentials

        finally:
            await server.stop()


def load_config(config_path: str) -> Dict[str, Any]:
    """Load configuration from JSON file."""
    try:
        with open(config_path, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        logger.error(f"❌ Config file not found: {config_path}")
        sys.exit(1)
    except json.JSONDecodeError as e:
        logger.error(f"❌ Invalid JSON in config file: {e}")
        sys.exit(1)


def save_credentials(credentials: Dict[str, Any], output_dir: str = "output"):
    """Save app credentials to output/{app_id}.env file only."""
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    app_id = credentials.get('id', 'unknown')
    app_name = credentials.get('name', 'unknown')

    # Save everything to output/{app_id}.env
    env_file = output_path / f"{app_id}.env"
    with open(env_file, 'w') as f:
        f.write(f"# GitHub App: {app_name}\n")
        f.write(f"# Created: {credentials.get('created_at', 'N/A')}\n")
        f.write(f"# Owner: {credentials.get('owner', {}).get('login', 'N/A')}\n")
        f.write("\n")
        f.write(f"GITHUB_APP_ID={credentials.get('id', '')}\n")
        f.write(f"GITHUB_APP_NAME={credentials.get('name', '')}\n")
        f.write(f"GITHUB_APP_CLIENT_ID={credentials.get('client_id', '')}\n")
        f.write(f"GITHUB_APP_CLIENT_SECRET={credentials.get('client_secret', '')}\n")
        f.write(f"GITHUB_APP_WEBHOOK_SECRET={credentials.get('webhook_secret', '')}\n")
        f.write("\n")
        f.write("# Private Key (PEM format)\n")
        if 'pem' in credentials:
            pem_content = credentials['pem']
            # Use single quotes for the f-string to avoid conflicts with double quotes in the value
            f.write(f'GITHUB_APP_PRIVATE_KEY="{pem_content}"\n')

    # Set restrictive permissions on the .env file
    os.chmod(env_file, 0o600)

    logger.info(f"✓ Saved credentials to {env_file}")


async def main():
    """Main entry point."""
    parser = ArgumentParser(description="Automate GitHub App creation using Manifest Flow")
    parser.add_argument(
        '--config',
        default='config.json',
        help='Path to configuration file (default: config.json)'
    )
    parser.add_argument(
        '--app-name',
        required=True,
        help='Name for the GitHub App'
    )
    parser.add_argument(
        '--gh-org',
        help='GitHub organization name (optional, creates personal app if not specified)'
    )
    parser.add_argument(
        '--enterprise-url',
        help='GitHub Enterprise URL (optional, defaults to github.com)'
    )
    parser.add_argument(
        '--callback-port',
        type=int,
        default=3000,
        help='Port for the callback server (default: 3000)'
    )
    parser.add_argument(
        '--output-dir',
        default='output',
        help='Directory to save credentials (default: output)'
    )
    parser.add_argument(
        '--debug',
        action='store_true',
        help='Enable debug mode (show browser, save screenshots)'
    )

    args = parser.parse_args()

    # Get credentials from environment
    username = os.environ.get('GH_USERNAME')
    password = os.environ.get('GH_PASSWORD')

    if not username or not password:
        logger.error("❌ GH_USERNAME and GH_PASSWORD environment variables must be set")
        sys.exit(1)

    # Load configuration
    config = load_config(args.config)

    # Create app
    creator = GitHubAppCreator(
        username=username,
        password=password,
        config=config,
        app_name=args.app_name,
        gh_org=args.gh_org,
        enterprise_url=args.enterprise_url,
        callback_port=args.callback_port,
        debug=args.debug
    )

    try:
        logger.info("=" * 60)
        logger.info("Starting GitHub App creation automation")
        logger.info("=" * 60)

        credentials = await creator.run()

        logger.info("=" * 60)
        logger.info("✓ GitHub App created successfully!")
        logger.info("=" * 60)
        logger.info(f"App ID: {credentials.get('id')}")
        logger.info(f"App Name: {credentials.get('name')}")
        logger.info(f"Client ID: {credentials.get('client_id')}")
        logger.info(f"Owner: {credentials.get('owner', {}).get('login', 'N/A')}")
        logger.info("=" * 60)

        # Save credentials
        save_credentials(credentials, args.output_dir)

        logger.info("\n✓ All done! Your GitHub App is ready to use.")

    except Exception as e:
        logger.error(f"❌ Failed to create GitHub App: {e}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
