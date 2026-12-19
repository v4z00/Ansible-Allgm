"""Substitute local branches for remote releases in legacy transaction fixtures."""


def substitute_release_transport(repo, state):
    # This file is written only into disposable projects. The separate release-trust
    # tests use Git tag objects and OpenSSH to exercise the actual trust boundary.
    source = repo / "tools/release_trust.py"
    with source.open("a") as stream:
        stream.write(f"\n\nFIXTURE_STATE = Path({str(state)!r})\n")
        stream.write(
            '''
import github_https as fixture_github


class Policy:
    generation = 1

    def rule(self, module, url, channel):
        tag = 'v0.0.0' if channel == 'stable' else 'staging/v0.0.0-test.1'
        return None, None, tag_version(channel, tag)

    def warns_about_unsigned(self):
        return False


class History(History):
    def __init__(self, policy, controller):
        super().__init__(policy, controller, FIXTURE_STATE)


def fetch_release(policy, name, url, channel, destination, *, controller, token_file='', **kwargs):
    branch = 'staging' if channel == 'staging' else 'main'
    fixture_github.clone_branch(url, destination, branch, token_file, controller)
    version = (destination / 'VERSION.txt').read_text().strip()
    if not re.fullmatch(VERSION, version):
        version += '.0'
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=destination).decode().strip()
    tag = 'staging/v' + version + '-test.1' if channel == 'staging' else 'v' + version
    return Release(name, channel, url, tag, commit, commit, 'SHA256:fixture')
'''
        )
