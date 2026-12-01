from player.heard import project_heard
from program.packages import decode_package


def receive_session(sessions, document):
    package = decode_package(document)
    state = sessions.receive(package)
    return project_heard(state)
