from dataclasses import dataclass

from app.issuing.tickets import IssuedManifest, load_issued_manifest
from app.service import Problem, SEATS, database


@dataclass(frozen=True)
class CloseContext:
    manifest: IssuedManifest

    @property
    def scene_id(self):
        return self.manifest.scene_id

    @property
    def revision(self):
        return self.manifest.script.revision

    def authorized_fragment(self, seat, fragment_id):
        if seat not in SEATS or fragment_id not in self.revision.choices[seat]:
            raise Problem(422, 'return_fragment_not_authorized')
        return self.revision.fragments[fragment_id]


def load_close_context(issuing_path, scene_id):
    with database(issuing_path, readonly=True) as connection:
        manifest = load_issued_manifest(connection, scene_id)
    if manifest is None:
        raise Problem(404, 'issued_scene_not_found')
    return CloseContext(manifest)
