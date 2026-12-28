"""The API contract version: bumped by one on a breaking change (a removed or renamed field, a
changed type, a removed route); an added route or optional field is not breaking.

``GET /api/health`` returns it as ``contract_version``; ``contract/VERSION`` holds the same number.
"""

CONTRACT_VERSION = 3
