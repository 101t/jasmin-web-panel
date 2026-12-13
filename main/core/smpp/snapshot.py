from main.core.exceptions import JasminError
from .conn import TelnetConnection
from .smppccm import SMPPCCM

# Listings that make up a snapshot. SMPP connectors are shown one by one (``smppccm -s``):
# their list also carries live counters that would show up as changes in every comparison.
LISTINGS = ('user -l', 'group -l', 'filter -l', 'mtrouter -l', 'morouter -l', 'httpccm -l')
_FAILURE_WORDS = ('Cannot', 'Failed', 'Error', 'Unknown', 'Usage')


class Snapshots(TelnetConnection):
    """Save and load named jcli configuration profiles."""

    def capture(self):
        data = {command: self.run_command(command) for command in LISTINGS}
        for connector in SMPPCCM.parse_list(self.run_command('smppccm -l')):
            command = 'smppccm -s %s' % connector['cid']
            data[command] = self.run_command(command)
        return data

    def _profile_command(self, command):
        output = self.run_command(command)
        if any(word in output for word in _FAILURE_WORDS):
            raise JasminError(output)
        return output

    def save_profile(self, profile):
        return self._profile_command('persist -p %s' % profile)

    def load_profile(self, profile):
        """Load a saved profile into the running gateway and keep it across restarts."""
        output = self._profile_command('load -p %s' % profile)
        self.persist()
        return output
