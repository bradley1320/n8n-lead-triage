"""Website form leads into Google Sheets, sorted by Claude into hot, warm, cold or spam,
with a Gmail alert for hot ones: an n8n workflow run in Docker

Import contract, enforced by tests/test_import_surface.py: importing this
package must not pull any optional dependency. Heavy deps are declared in
[project.optional-dependencies] and imported inside the function that uses them.
"""

__all__ = []
