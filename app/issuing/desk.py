from app.issuing.issue import issue_pair
from app.issuing.preview import preview_issuing
from app.issuing.tickets import get_ticket, initialize_tickets
from app.scripts.drafts import create_draft, encode_draft, get_draft, initialize_drafts
from app.scripts.freeze import (encode_frozen_script, freeze_revision, get_frozen_revision,
                                initialize_frozen_scripts)
from app.service import (JSONHandler, Problem, database, desk_arguments, fields, read_key,
                         run_server, seat_id, text)


def initialize_issuing_desk(path):
    with database(path) as connection:
        initialize_drafts(connection)
        initialize_frozen_scripts(connection)
        initialize_tickets(connection)


class IssuingHandler(JSONHandler):
    def dispatch(self, method, path, value):
        settings = self.server.settings
        with database(settings['path'], readonly=(method == 'GET')) as connection:
            match method, path:
                case 'POST', '/draft':
                    return 200, encode_draft(create_draft(connection, value))
                case 'GET', '/draft':
                    fields(value, 'revision_id')
                    return 200, encode_draft(get_draft(connection, text(value['revision_id'], 'revision_id')))
                case 'POST', '/freeze':
                    fields(value, 'revision_id')
                    script = freeze_revision(connection, text(value['revision_id'], 'revision_id'))
                    return 200, encode_frozen_script(script)
                case 'GET', '/freeze':
                    fields(value, 'revision_id')
                    script = get_frozen_revision(connection, text(value['revision_id'], 'revision_id'))
                    return 200, encode_frozen_script(script)
                case 'POST', '/preview':
                    if 'choices' in value:
                        fields(value, 'revision_id', 'choices')
                        if not isinstance(value['choices'], dict):
                            raise Problem(400, 'invalid_choices')
                    else:
                        fields(value, 'revision_id')
                    verdict = preview_issuing(connection, text(value['revision_id'], 'revision_id'),
                                              value.get('choices'))
                    return 200, verdict.payload()
                case 'POST', '/issue':
                    fields(value, 'scene_id', 'revision_id', 'issue_id')
                    result = issue_pair(connection, text(value['scene_id'], 'scene_id'),
                                        text(value['revision_id'], 'revision_id'),
                                        text(value['issue_id'], 'issue_id'), settings['key'])
                    return 200, result
                case 'GET', '/ticket':
                    fields(value, 'scene_id', 'seat')
                    return 200, get_ticket(connection, text(value['scene_id'], 'scene_id'), seat_id(value['seat']))
        raise Problem(404, 'unknown_route')


def main(argv=None):
    args = desk_arguments('Issuing desk').parse_args(argv)
    key = read_key(args.key)
    initialize_issuing_desk(args.db)
    run_server(IssuingHandler, args.port, path=args.db, key=key)


if __name__ == '__main__':
    main()
