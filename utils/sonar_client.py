import requests
from typing import Dict, List, Optional

class SonarClient:
    def __init__(self, host_url: str, token: str):
        self.host_url = host_url.rstrip('/')
        self.token = token
        self.session = requests.Session()
        self.session.auth = (token, '')
    
    def fetch_issues(self, project_key: str, page_size: int = 500) -> Dict:
        api_url = f"{self.host_url}/api/issues/search"
        params = {
            "componentKeys": project_key,
            "ps": min(page_size, 500),
            "p": 1
        }
        
        all_issues = []
        total = 0
        
        try:
            response = self.session.get(api_url, params=params)
            response.raise_for_status()
            data = response.json()
            
            total = data.get("total", 0)
            all_issues.extend(data.get("issues", []))
            
            total_pages = (total + page_size - 1) // page_size
            
            for page in range(2, total_pages + 1):
                params["p"] = page
                response = self.session.get(api_url, params=params)
                response.raise_for_status()
                data = response.json()
                all_issues.extend(data.get("issues", []))
            
            result = {
                "total": total,
                "projectKey": project_key,
                "issues": self._format_issues(all_issues)
            }
            
            return result
            
        except requests.exceptions.RequestException as e:
            raise Exception(f"Failed to fetch SonarQube report: {str(e)}")
    
    def _format_issues(self, issues: List[Dict]) -> List[Dict]:
        formatted = []
        
        for issue in issues:
            formatted_issue = {
                "key": issue.get("key"),
                "severity": issue.get("severity"),
                "type": issue.get("type"),
                "component": issue.get("component"),
                "message": issue.get("message"),
                "line": issue.get("line"),
                "status": issue.get("status"),
                "author": issue.get("author"),
                "creationDate": issue.get("creationDate"),
                "updateDate": issue.get("updateDate")
            }
            
            if "flows" in issue and issue["flows"]:
                formatted_issue["flows"] = issue["flows"]
            
            if "tags" in issue and issue["tags"]:
                formatted_issue["tags"] = issue["tags"]
            
            formatted.append(formatted_issue)
        
        return formatted
    
    def fetch_hotspots(self, project_key: str) -> Dict:
        api_url = f"{self.host_url}/api/hotspots/search"
        params = {
            "projectKey": project_key,
            "ps": 500
        }
        
        try:
            response = self.session.get(api_url, params=params)
            response.raise_for_status()
            data = response.json()
            
            return {
                "total": data.get("paging", {}).get("total", 0),
                "hotspots": data.get("hotspots", [])
            }
            
        except requests.exceptions.RequestException as e:
            raise Exception(f"Failed to fetch security hotspots: {str(e)}")
    
    def fetch_measures(self, project_key: str, metrics: Optional[List[str]] = None) -> Dict:
        if metrics is None:
            metrics = [
                'bugs', 'vulnerabilities', 'code_smells',
                'security_hotspots', 'coverage', 'duplicated_lines_density',
                'ncloc', 'reliability_rating', 'security_rating', 'sqale_rating'
            ]
        
        api_url = f"{self.host_url}/api/measures/component"
        params = {
            "component": project_key,
            "metricKeys": ",".join(metrics)
        }
        
        try:
            response = self.session.get(api_url, params=params)
            response.raise_for_status()
            data = response.json()
            
            measures = {}
            for measure in data.get("component", {}).get("measures", []):
                measures[measure["metric"]] = measure.get("value")
            
            return {
                "projectKey": project_key,
                "measures": measures
            }
            
        except requests.exceptions.RequestException as e:
            raise Exception(f"Failed to fetch project measures: {str(e)}")
