# Automated SonarCloud Analyzer

Automated GitHub repository security analysis using SonarCloud.

## Quick Start

```bash
python3 automated_analyzer.py https://github.com/user/repo
```

## Prerequisites

- Python 3.12+
- Git
- SonarQube Scanner CLI
- SonarCloud account

## Configuration

Create `.env` file:

```bash
SONAR_TOKEN=your_token_here
SONAR_ORGANIZATION=your_org
```

## Usage

```bash
python3 automated_analyzer.py https://github.com/user/repo
```

Report saved to: `reports/analysis-report.json`

## Output

JSON report with:
- Bugs
- Vulnerabilities  
- Code Smells
- Security Hotspots
- Code Metrics
- Quality Ratings
