# Oracle session runbook (needs one-time sudo, reversible)

1. Create the isolated bridge (the emulator wants a routable interface):

       sudo ip link add name br0 type bridge && sudo ip addr add 169.254.2.2/24 dev br0 && sudo ip link set br0 up
       # remove later: sudo ip link del br0

2. Boot the oracle stack (donor firmware under QEMU-PPC32):

       /home/<user>/Desktop/Sonos\ RE/tools/oracle.sh all

3. Probe the oracle (ground truth to diff against sonosvm):

       curl -s http://127.0.0.1:1400/status
       curl -s http://127.0.0.1:1400/xml/device_description.xml
       # then: GroupManagement.AddMember between two oracle instances, hwptp bus
       # capture via strace of anacapad for hm:// payloads (shim will be extended).

4. Compare and log results in docs/PROTOCOL.md (evidence per claim).
