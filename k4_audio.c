// K4-Pat backend. An inherited Linux SOCK_SEQPACKET socket carries mono S16LE.
// Acknowledged writes bound the queue. A dead bridge must stop the modem.
static int audio_fd = -1;
static void bridge_error(void)
{
    fprintf(stderr, "K4 bridge disconnected or refused operation\n");
    exit(2);
}

int InitSound(void)
{
    if (audio_fd >= 0) return 1;
    const char *value = getenv("K4_AUDIO_FD");
    char *end;
    long fd = value ? strtol(value, &end, 10) : -1;
    if (fd < 3 || fd > 0x7fffffff || *end) bridge_error();
    audio_fd = (int)fd;
    struct timeval timeout = {2, 0};
    if (setsockopt(audio_fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout) ||
        setsockopt(audio_fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout))
        bridge_error();
    return 1;
}

int CloseSoundCard(void) { return 0; } // socket lifetime matches modem process

static void bridge_exchange(char op, short *samples, int count)
{
    unsigned char msg[1 + SendSize * 2];
    if (count < 0 || count > SendSize) bridge_error();
    msg[0] = op;
    if (count) memcpy(msg + 1, samples, count * 2);
    if (send(audio_fd, msg, 1 + count * 2, MSG_NOSIGNAL) != 1 + count * 2)
        bridge_error();
    for (;;) {
        int n = recv(audio_fd, msg, sizeof msg, MSG_TRUNC);
        if (n == 1 && msg[0] == 'A') return;
        if (n != 1 + ReceiveSize * 2 || msg[0] != 'R') bridge_error();
        // Ignore capture packets queued just before key-up.
    }
}

// Arm the bridge's final-ID wait before Pat can see DISCONNECTED. Subsequent
// progress notifications are one-way so they never consume buffered RX audio.
void K4IDEvent(char op)
{
    if (op == 'P')
        bridge_exchange(op, NULL, 0);
    else if (send(audio_fd, &op, 1, MSG_NOSIGNAL) != 1)
        bridge_error();
}

static int SoundCardRead(short *samples, unsigned int count)
{
    unsigned char msg[1 + ReceiveSize * 2];
    int n = recv(audio_fd, msg, sizeof msg, MSG_DONTWAIT | MSG_TRUNC);
    if (n < 0 && (errno == EAGAIN || errno == EINTR)) return 0;
    if (n != sizeof msg || msg[0] != 'R' || count != ReceiveSize) bridge_error();
    memcpy(samples, msg + 1, count * 2);
    return count;
}

int Index = 0;
short *SendtoCard(short *buf, int n)
{
    if (n) bridge_exchange('D', buf, n);
    if (txwff) WriteWav(buf, n, txwff);
    return buf;
}
