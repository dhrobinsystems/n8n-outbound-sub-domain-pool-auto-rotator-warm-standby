# Environment & secrets
.env
.env.*
!.env.example
*.pem
*.key
*.p12
*.pfx

# n8n local / runtime artifacts
.n8n/
*.n8n-backup
n8n-export-*.json

# Python
__pycache__/
*.py[cod]
*$py.class
*.egg-info/
.pytest_cache/
.coverage
htmlcov/
.venv/
venv/
env/

# Node / Editor / OS
node_modules/
.DS_Store
Thumbs.db
.vscode/
.idea/
*.swp
*.swo

# Logs & temporary outputs
*.log
logs/
tmp/
temp/