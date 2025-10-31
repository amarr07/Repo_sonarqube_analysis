#!/usr/bin/env python3

import os
import sys
import subprocess
import tempfile
import shutil
import json
import time
import re
from pathlib import Path
from datetime import datetime
import requests

def load_env_file():
    env_file = Path(__file__).parent / ".env"
    if env_file.exists():
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    line = line.replace('export ', '')
                    key, value = line.split('=', 1)
                    value = value.strip('"').strip("'")
                    os.environ[key] = value

load_env_file()

SONAR_HOST = "https://sonarcloud.io"
SONAR_TOKEN = os.environ.get("SONAR_TOKEN", "")
SONAR_ORGANIZATION = os.environ.get("SONAR_ORGANIZATION", "")

if not SONAR_TOKEN:
    print("❌ Error: SONAR_TOKEN not found in .env file")
    sys.exit(1)

if not SONAR_ORGANIZATION:
    print("❌ Error: SONAR_ORGANIZATION not found in .env file")
    sys.exit(1)

def print_header(title):
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)

def print_step(step_num, total_steps, message):
    print(f"\n[{step_num}/{total_steps}] {message}")

def extract_repo_name(repo_url):
    repo_url = repo_url.strip().rstrip('/')
    
    if repo_url.startswith('git@github.com:'):
        repo_url = repo_url.replace('git@github.com:', '')
    elif 'github.com/' in repo_url:
        repo_url = repo_url.split('github.com/')[-1]
    
    repo_url = repo_url.replace('.git', '')
    
    parts = repo_url.split('/')
    if len(parts) >= 2:
        owner = parts[-2]
        repo = parts[-1]
        return owner, repo
    
    return None, None

def generate_project_key(owner, repo):
    safe_owner = re.sub(r'[^a-zA-Z0-9_\-.]', '_', owner)
    safe_repo = re.sub(r'[^a-zA-Z0-9_\-.]', '_', repo)
    return f"{SONAR_ORGANIZATION}_{safe_owner}_{safe_repo}"

def create_sonarcloud_project(project_key, project_name):
    print(f"   Creating project: {project_key}")
    
    url = f"{SONAR_HOST}/api/projects/create"
    
    params = {
        "organization": SONAR_ORGANIZATION,
        "project": project_key,
        "name": project_name
    }
    
    headers = {
        "Authorization": f"Bearer {SONAR_TOKEN}"
    }
    
    try:
        response = requests.post(url, params=params, headers=headers, timeout=30)
        
        if response.status_code == 200:
            print("   ✅ Project created successfully")
            return True
        elif response.status_code == 400:
            error_msg = response.text.lower()
            if "already exists" in error_msg or "already" in error_msg:
                print("   ✅ Project already exists (will reuse)")
                return True
            else:
                print(f"   ⚠️  API Error: {response.text}")
                return False
        else:
            print(f"   ⚠️  Failed to create project: {response.status_code}")
            print(f"   Response: {response.text}")
            return False
            
    except requests.exceptions.RequestException as e:
        print(f"   ⚠️  Network error: {str(e)}")
        return False

def clone_repository(repo_url, target_dir):
    print(f"   Cloning from: {repo_url}")
    
    result = subprocess.run(
        ["git", "clone", "--depth", "1", repo_url, target_dir],
        capture_output=True,
        text=True
    )
    
    if result.returncode != 0:
        print(f"   ❌ Clone failed: {result.stderr}")
        return False
    
    print("   ✅ Repository cloned")
    return True

def run_sonar_scanner(repo_path, project_key):
    print(f"   Running scanner on: {repo_path}")
    print(f"   Project key: {project_key}")
    
    original_dir = os.getcwd()
    os.chdir(repo_path)
    
    try:
        result = subprocess.run([
            "sonar-scanner",
            f"-Dsonar.projectKey={project_key}",
            f"-Dsonar.organization={SONAR_ORGANIZATION}",
            "-Dsonar.sources=.",
            "-Dsonar.sourceEncoding=UTF-8",
            f"-Dsonar.host.url={SONAR_HOST}",
            f"-Dsonar.login={SONAR_TOKEN}"
        ], capture_output=True, text=True, timeout=300)
        
        if result.returncode != 0:
            print("   ❌ Scanner failed!")
            print("\n--- Scanner Output ---")
            print(result.stdout)
            if result.stderr:
                print("\n--- Scanner Errors ---")
                print(result.stderr)
            return False
        
        print("   ✅ Scanner completed successfully")
        
        for line in result.stdout.split('\n'):
            if 'ceTaskId' in line or 'task?' in line:
                print(f"   {line.strip()}")
        
        return True
        
    except subprocess.TimeoutExpired:
        print("   ❌ Scanner timeout (>5 minutes)")
        return False
    finally:
        os.chdir(original_dir)

def wait_for_analysis_completion(project_key, max_wait=60):
    print("   Waiting for SonarCloud to process results...")
    
    url = f"{SONAR_HOST}/api/ce/component"
    params = {"component": project_key}
    headers = {"Authorization": f"Bearer {SONAR_TOKEN}"}
    
    start_time = time.time()
    
    while time.time() - start_time < max_wait:
        try:
            response = requests.get(url, params=params, headers=headers, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                if data.get("queue"):
                    print("   ⏳ Still in queue...", end='\r')
                    time.sleep(3)
                    continue
                
                current = data.get("current")
                if current:
                    status = current.get("status")
                    if status == "SUCCESS":
                        print("   ✅ Analysis processing complete     ")
                        return True
                    elif status in ["PENDING", "IN_PROGRESS"]:
                        print(f"   ⏳ Status: {status}...", end='\r')
                        time.sleep(3)
                        continue
                    else:
                        print(f"   ⚠️  Status: {status}")
                        return False
                else:
                    print("   ✅ Analysis appears ready")
                    return True
            
            time.sleep(3)
            
        except Exception as e:
            print(f"   ⚠️  Error checking status: {str(e)}")
            time.sleep(3)
    
    print("   ⚠️  Timeout waiting for analysis")
    return True

def fetch_issues(project_key):
    print("   Fetching issues...")
    
    url = f"{SONAR_HOST}/api/issues/search"
    headers = {"Authorization": f"Bearer {SONAR_TOKEN}"}
    
    all_issues = []
    page = 1
    page_size = 500
    
    while True:
        params = {
            "componentKeys": project_key,
            "ps": page_size,
            "p": page
        }
        
        try:
            response = requests.get(url, params=params, headers=headers, timeout=30)
            
            if response.status_code != 200:
                print(f"   ⚠️  Failed to fetch issues: {response.status_code}")
                break
            
            data = response.json()
            issues = data.get("issues", [])
            all_issues.extend(issues)
            
            total = data.get("total", 0)
            
            if len(all_issues) >= total or len(issues) < page_size:
                break
            
            page += 1
            
        except Exception as e:
            print(f"   ⚠️  Error fetching issues: {str(e)}")
            break
    
    print(f"   ✅ Found {len(all_issues)} issues")
    return all_issues

def fetch_hotspots(project_key):
    print("   Fetching security hotspots...")
    
    url = f"{SONAR_HOST}/api/hotspots/search"
    headers = {"Authorization": f"Bearer {SONAR_TOKEN}"}
    
    all_hotspots = []
    page = 1
    page_size = 500
    
    while True:
        params = {
            "projectKey": project_key,
            "ps": page_size,
            "p": page
        }
        
        try:
            response = requests.get(url, params=params, headers=headers, timeout=30)
            
            if response.status_code != 200:
                print(f"   ⚠️  Failed to fetch hotspots: {response.status_code}")
                break
            
            data = response.json()
            hotspots = data.get("hotspots", [])
            all_hotspots.extend(hotspots)
            
            paging = data.get("paging", {})
            total = paging.get("total", 0)
            
            if len(all_hotspots) >= total or len(hotspots) < page_size:
                break
            
            page += 1
            
        except Exception as e:
            print(f"   ⚠️  Error fetching hotspots: {str(e)}")
            break
    
    print(f"   ✅ Found {len(all_hotspots)} security hotspots")
    return all_hotspots

def fetch_measures(project_key):
    print("   Fetching code metrics...")
    
    url = f"{SONAR_HOST}/api/measures/component"
    headers = {"Authorization": f"Bearer {SONAR_TOKEN}"}
    
    metric_keys = [
        "ncloc",
        "coverage",
        "bugs",
        "vulnerabilities",
        "code_smells",
        "security_hotspots",
        "sqale_rating",
        "reliability_rating",
        "security_rating",
        "duplicated_lines_density",
        "complexity"
    ]
    
    params = {
        "component": project_key,
        "metricKeys": ",".join(metric_keys)
    }
    
    try:
        response = requests.get(url, params=params, headers=headers, timeout=30)
        
        if response.status_code != 200:
            print(f"   ⚠️  Failed to fetch metrics: {response.status_code}")
            return {}
        
        data = response.json()
        component = data.get("component", {})
        measures = component.get("measures", [])
        
        metrics = {}
        for measure in measures:
            metric = measure.get("metric")
            value = measure.get("value")
            metrics[metric] = value
        
        print(f"   ✅ Retrieved {len(metrics)} metrics")
        return metrics
        
    except Exception as e:
        print(f"   ⚠️  Error fetching metrics: {str(e)}")
        return {}

def format_issues_by_severity(issues):
    by_severity = {
        "BLOCKER": [],
        "CRITICAL": [],
        "MAJOR": [],
        "MINOR": [],
        "INFO": []
    }
    
    for issue in issues:
        severity = issue.get("severity", "INFO")
        by_severity[severity].append({
            "type": issue.get("type"),
            "rule": issue.get("rule"),
            "message": issue.get("message"),
            "file": issue.get("component", "").split(":")[-1],
            "line": issue.get("line"),
            "status": issue.get("status")
        })
    
    return by_severity

def save_report(repo_name, project_key, issues, hotspots, metrics):
    print("   Generating report...")
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_dir = Path(__file__).parent / "reports"
    report_dir.mkdir(exist_ok=True)
    
    issues_by_severity = format_issues_by_severity(issues)
    
    bugs = [i for i in issues if i.get("type") == "BUG"]
    vulnerabilities = [i for i in issues if i.get("type") == "VULNERABILITY"]
    code_smells = [i for i in issues if i.get("type") == "CODE_SMELL"]
    
    report = {
        "metadata": {
            "repository": repo_name,
            "project_key": project_key,
            "analysis_date": datetime.now().isoformat(),
            "sonarcloud_url": f"{SONAR_HOST}/dashboard?id={project_key}"
        },
        "summary": {
            "total_issues": len(issues),
            "bugs": len(bugs),
            "vulnerabilities": len(vulnerabilities),
            "code_smells": len(code_smells),
            "security_hotspots": len(hotspots)
        },
        "metrics": metrics,
        "issues": {
            "by_severity": {
                "blocker": len(issues_by_severity["BLOCKER"]),
                "critical": len(issues_by_severity["CRITICAL"]),
                "major": len(issues_by_severity["MAJOR"]),
                "minor": len(issues_by_severity["MINOR"]),
                "info": len(issues_by_severity["INFO"])
            },
            "details": issues_by_severity
        },
        "security_hotspots": [
            {
                "message": h.get("message"),
                "file": h.get("component", "").split(":")[-1],
                "line": h.get("line"),
                "status": h.get("status"),
                "category": h.get("securityCategory")
            }
            for h in hotspots
        ]
    }
    
    report_file = report_dir / f"full-analysis-{repo_name}-{timestamp}.json"
    with open(report_file, 'w') as f:
        json.dump(report, f, indent=2)
    
    print(f"   ✅ Report saved: {report_file}")
    
    latest_file = report_dir / "analysis-report.json"
    with open(latest_file, 'w') as f:
        json.dump(report, f, indent=2)
    
    print(f"   ✅ Latest report: {latest_file}")
    
    return report_file

def print_summary(report_data):
    print_header("Analysis Summary")
    
    summary = report_data["summary"]
    metrics = report_data["metrics"]
    
    print("\n📊 Issue Counts:")
    print(f"   Total Issues:        {summary['total_issues']}")
    print(f"   🐛 Bugs:             {summary['bugs']}")
    print(f"   🔒 Vulnerabilities:  {summary['vulnerabilities']}")
    print(f"   💨 Code Smells:      {summary['code_smells']}")
    print(f"   🔐 Security Hotspots: {summary['security_hotspots']}")
    
    print("\n📏 Code Metrics:")
    if "ncloc" in metrics:
        print(f"   Lines of Code:       {metrics['ncloc']}")
    if "complexity" in metrics:
        print(f"   Complexity:          {metrics['complexity']}")
    if "duplicated_lines_density" in metrics:
        print(f"   Duplication:         {metrics['duplicated_lines_density']}%")
    if "coverage" in metrics:
        print(f"   Coverage:            {metrics['coverage']}%")
    
    print("\n🎯 Quality Ratings:")
    ratings = {"A": "⭐⭐⭐⭐⭐", "B": "⭐⭐⭐⭐", "C": "⭐⭐⭐", "D": "⭐⭐", "E": "⭐"}
    
    if "reliability_rating" in metrics:
        rating = chr(64 + int(float(metrics["reliability_rating"])))
        print(f"   Reliability:         {rating} {ratings.get(rating, '')}")
    
    if "security_rating" in metrics:
        rating = chr(64 + int(float(metrics["security_rating"])))
        print(f"   Security:            {rating} {ratings.get(rating, '')}")
    
    if "sqale_rating" in metrics:
        rating = chr(64 + int(float(metrics["sqale_rating"])))
        print(f"   Maintainability:     {rating} {ratings.get(rating, '')}")

def main():
    print_header("🚀 Automated SonarCloud Analyzer")
    
    print(f"\n✅ Organization: {SONAR_ORGANIZATION}")
    print("✅ Token: Configured")
    
    if len(sys.argv) > 1:
        repo_url = sys.argv[1]
    else:
        print("\n📝 Enter GitHub repository URL:")
        repo_url = sys.stdin.readline().strip()
    
    if not repo_url:
        print("\n❌ Error: No repository URL provided")
        print("\nUsage:")
        print("  python3 automated_analyzer.py https://github.com/user/repo")
        print("  echo 'https://github.com/user/repo' | python3 automated_analyzer.py")
        sys.exit(1)
    
    print(f"\n📦 Repository: {repo_url}")
    
    owner, repo = extract_repo_name(repo_url)
    if not owner or not repo:
        print("❌ Error: Could not parse repository URL")
        sys.exit(1)
    
    repo_name = f"{owner}_{repo}"
    project_key = generate_project_key(owner, repo)
    
    print(f"   Owner: {owner}")
    print(f"   Repo: {repo}")
    print(f"   Project Key: {project_key}")
    
    tmp_dir = tempfile.mkdtemp(prefix="sonarcloud_auto_")
    repo_path = os.path.join(tmp_dir, "repo")
    
    try:
        print_step(1, 5, "🔧 Creating SonarCloud Project")
        if not create_sonarcloud_project(project_key, f"{owner}/{repo}"):
            print("\n⚠️  Warning: Could not create project, will try to proceed...")
        
        print_step(2, 5, "📥 Cloning Repository")
        if not clone_repository(repo_url, repo_path):
            print("\n❌ Failed to clone repository")
            sys.exit(1)
        
        print_step(3, 5, "🔍 Running SonarCloud Analysis")
        if not run_sonar_scanner(repo_path, project_key):
            print("\n❌ Failed to run scanner")
            sys.exit(1)
        
        print_step(4, 5, "📊 Fetching Analysis Results")
        wait_for_analysis_completion(project_key)
        
        issues = fetch_issues(project_key)
        hotspots = fetch_hotspots(project_key)
        metrics = fetch_measures(project_key)
        
        print_step(5, 5, "📄 Generating Report")
        report_file = save_report(repo_name, project_key, issues, hotspots, metrics)
        
        with open(report_file, 'r') as f:
            report_data = json.load(f)
        
        print_summary(report_data)
        
        print_header("✅ Analysis Complete!")
        print(f"\n📁 Report saved to: {report_file}")
        print("\n🌐 View in SonarCloud:")
        print(f"   {SONAR_HOST}/dashboard?id={project_key}")
        print()
        
    except KeyboardInterrupt:
        print("\n\n⚠️  Analysis interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        print("\n🧹 Cleaning up temporary files...")
        os.chdir("/")
        shutil.rmtree(tmp_dir, ignore_errors=True)
        print("   ✅ Cleanup complete")

if __name__ == "__main__":
    main()
