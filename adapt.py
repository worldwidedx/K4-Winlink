"""Apply the K4 transport only to a staged copy of ardopcf 1.0.4.1.3."""
from pathlib import Path
import re

root = Path("build/ardop/src")
path = root / "linux/ALSASound.c"
source = path.read_text()

def replace_region(first, after, replacement):
    global source
    start = source.index(first)
    end = source.index(after, start)
    source = source[:start] + replacement + "\n" + source[end:]

replace_region("#include <alsa/asoundlib.h>", "#include <signal.h>", """
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <time.h>
#include <sys/time.h>
""")
replace_region("#define SHARECAPTURE", "void gpioSetMode", "")
replace_region("snd_pcm_uframes_t", "int dir;", "")
replace_region("snd_pcm_sframes_t MaxAvail", "#include <stdarg.h>", "")
replace_region("// ALSA Code", "int min = 0,", Path("k4_audio.c").read_text())
replace_region("void StartCodec(char * strFault)", "void StartCapture()", """
void StartCodec(char *fault) { *fault = 0; InitSound(); }
void StopCodec(char *fault) { *fault = 0; CloseSoundCard(); }
""")
replace_region("void SoundFlush()", "SoundIsPlaying = FALSE;", """
void SoundFlush()
{
    AddTrailer();
    SendtoCard(&buffer[Index][0], Number);
    // The bridge drains the final frame before acknowledging KeyPTT(FALSE).
    """)
replace_region('if (strcmp(PlaybackDevice, "NOSOUND") != 0)\n\t\tOpenSoundCapture', 'StartCapture();', '')
replace_region("if (!RadioControl)\n\t\tif (blnPTT)", 'ZF_LOGD("[Main.KeyPTT]', """
    if (!!blnPTT != !!blnLastPTT)
        bridge_exchange(blnPTT ? 'K' : 'U', NULL, 0);
    """)
path.write_text(source)
# A normal DISC or END schedules a final ID, sometimes after the peer's
# Morse ID and the busy detector clear. Leave ARDOP's scheduling untouched.
def id_hooks(filename, edits):
    path = root / "common" / filename
    text = path.read_text()
    for pattern, replacement, expected in edits:
        text, count = re.subn(pattern, replacement, text)
        if count != expected:
            raise ValueError(f"Unexpected {filename} ID hooks: {count} vs {expected}")
    path.write_text("extern void K4IDEvent(char op);\n" + text)

# Exclude the forced disconnect when no END was received.
id_hooks("ARQ.c", [
    (r'QueueCommandToHost\("DISCONNECTED"\);(?=[^\n]*\n\s*ZF_LOGI\("\[STATUS: ARQ CONNECTION ENDED)',
     r"""K4IDEvent('P'); \g<0>""", 6),
])
id_hooks("ARDOPC.c", [
    (r"Mod4FSKDataAndPlay\(IDFRAME,", r"K4IDEvent('I');\n\t\g<0>", 1),
    # Both SoundFlush calls wait for the bridge to drain and confirm RX.
    (r"sendCWID\(id_to_send\);", r"\g<0>\n\tK4IDEvent('F');", 1),
])
id_hooks("Modulate.c", [
    (r"initFilter\(500,1500\);  // This keys PTT", r"K4IDEvent('C');\n\t\g<0>", 1),
])

# The host interface is for Pat on the K4 only.
tcp = root / "common/TCPHostInterface.c"
text = tcp.read_text()
assert text.count("INADDR_ANY") == 2
tcp.write_text(text.replace("INADDR_ANY", "htonl(INADDR_LOOPBACK)"))
