# GitHub App Creation Automation

Automate the creation of GitHub Apps using the Manifest Flow with Playwright browser automation.

## Features

- ✅ Fully headless operation (works in CI/CD environments)
- ✅ No external services required (ngrok, smee.io, etc.)
- ✅ Supports both GitHub.com and GitHub Enterprise
- ✅ Supports organization and personal apps
- ✅ Secure credential handling
- ✅ Comprehensive error handling and logging
- ✅ Gradle-based build system
- ✅ Single file output: `output/{app-id}.env`

## Prerequisites

- Python 3.11+
- Java 8+ (for Gradle)
- GitHub account credentials (username/password without 2FA)
- Network access to GitHub

## Quick Start

### 1. Setup Dependencies

```bash
# Using Gradle (recommended)
gradlew.bat setup

# Or manually
pip install -r requirements.txt
playwright install chromium
```

### 2. Set Environment Variables

```bash
# Windows
set GH_USERNAME=your-github-username
set GH_PASSWORD=your-github-password

# Linux/Mac
export GH_USERNAME=your-github-username
export GH_PASSWORD=your-github-password
```

### 3. Create Your GitHub App

```bash
# Using Gradle
gradlew.bat createApp -PappName="My App Name"

# Using Python directly
python create_gh_app.py --app-name "My App Name"
```

## Usage Examples

### Personal GitHub App

```bash
gradlew.bat createApp -PappName="My Personal App"
```

### Organization GitHub App

```bash
gradlew.bat createApp -PappName="My Org App" -PghOrg="my-organization"
```

### With Debug Mode (Shows Browser)

```bash
gradlew.bat createApp -PappName="Test App" -Pdebug
```

### GitHub Enterprise

```bash
gradlew.bat createApp -PappName="Enterprise App" -PenterpriseUrl="https://github.mycompany.com"
```

### Direct Python Usage

```bash
# Personal app
python create_gh_app.py --app-name "My App"

# Organization app
python create_gh_app.py --app-name "My App" --gh-org "my-org"

# With debug mode
python create_gh_app.py --app-name "My App" --debug
```

## Configuration

### config.json

The app homepage URL is automatically generated:
- Personal: `https://github.com/settings/apps/{app-name}`
- Organization: `https://github.com/organizations/{org}/settings/apps/{app-name}`

Configure permissions and events:

```json
{
  "description": "My automated GitHub App",
  "webhook_url": "https://example.com/webhook",
  "public": false,
  "default_permissions": {
    "contents": "read",
    "metadata": "read",
    "issues": "write",
    "pull_requests": "write"
  },
  "default_events": [
    "push",
    "pull_request",
    "issues"
  ]
}
```

## Output File

Credentials are saved to a single file: **`output/{app-id}.env`**

Example: `output/123456.env`

```bash
# GitHub App: My App Name
# Created: 2026-02-08T14:30:00Z
# Owner: my-username

GITHUB_APP_ID=123456
GITHUB_APP_NAME=My App Name
GITHUB_APP_CLIENT_ID=Iv1.abc123def456
GITHUB_APP_CLIENT_SECRET=ghs_1234567890abcdef
GITHUB_APP_WEBHOOK_SECRET=webhook_secret_here

# Private Key (PEM format)
GITHUB_APP_PRIVATE_KEY="-----BEGIN RSA PRIVATE KEY-----
MIIEpAIBAAKCAQEA...
...full private key content...
-----END RSA PRIVATE KEY-----"
```

**File permissions**: 600 (owner read/write only)

**Load credentials in your app**:
```bash
# Source the file
source output/123456.env

# Or use with docker
docker run --env-file output/123456.env your-image
```

## Gradle Tasks

```bash
# Show all available tasks and help
gradlew.bat help

# Setup dependencies
gradlew.bat setup

# Create GitHub App
gradlew.bat createApp -PappName="My App"

# Run tests
gradlew.bat test

# Clean output files
gradlew.bat clean
```

## Command-Line Arguments

| Argument | Required | Default | Description |
|----------|----------|---------|-------------|
| `--app-name` | Yes | - | Name for the GitHub App |
| `--gh-org` | No | - | GitHub organization name |
| `--enterprise-url` | No | github.com | GitHub Enterprise URL |
| `--config` | No | config.json | Path to configuration file |
| `--callback-port` | No | 3000 | Port for callback server |
| `--output-dir` | No | output | Output directory |
| `--debug` | No | False | Enable debug mode |

**Required Environment Variables:**
- `GH_USERNAME` - GitHub username
- `GH_PASSWORD` - GitHub password

## Troubleshooting

### Debug Mode

Enable debug mode to troubleshoot issues:

```bash
python create_gh_app.py --app-name "My App" --debug
```

This will:
- Show the browser window (not headless)
- Save screenshots at each step
- Show detailed browser console logs

### Common Issues

**Port Already in Use**: Use `--callback-port 8080`

**Login Failed**: Check credentials and ensure 2FA is disabled

**2FA Detected**: Use an automation account without 2FA

**Timeout**: Run with `--debug` to see what's happening

## Security Best Practices

1. **Never commit** `output/` directory to version control (already in .gitignore)
2. **Secure the .env file** - contains all sensitive credentials
3. **Use secret management** in production (Vault, AWS Secrets Manager)
4. **Rotate credentials** regularly
5. **Delete credentials** after use if not needed

## Project Structure

```
github-app-creator/
├── create_gh_app.py          # Main automation script
├── config.json               # App configuration
├── requirements.txt          # Python dependencies
├── build.gradle              # Gradle build configuration
├── gradlew.bat               # Gradle wrapper (Windows)
├── gradlew                   # Gradle wrapper (Unix)
├── test_setup.py             # Component tests
├── .gitignore                # Git ignore rules
└── output/                   # Generated credentials (gitignored)
    └── {app-id}.env          # All credentials in one file
```

## License

MIT License - feel free to use and modify for your needs.
