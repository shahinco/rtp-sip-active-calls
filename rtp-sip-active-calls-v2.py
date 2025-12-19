#!/usr/bin/env python3
import curses, socket, struct, time, os, re, sys
from collections import deque, defaultdict

SIP_PORT = 5060
RTP_HEADER_LEN = 12

# ================= RTP =================
def parse_rtp(pkt):
    if len(pkt) < RTP_HEADER_LEN:
        return None
    if pkt[0] >> 6 != 2:
        return None
    seq, ts, ssrc = struct.unpack("!HII", pkt[2:12])
    return seq, ts, ssrc

# ================= SIP HELPERS =================
def sip_header(msg, name):
    m = re.search(rf"^{name}:\s*(.+)$", msg, re.I | re.M)
    return m.group(1).strip() if m else ""

def sdp_port(msg):
    m = re.search(r"m=audio\s+(\d+)", msg)
    return int(m.group(1)) if m else None

# ================= INTERFACE MENU =================
def select_iface(stdscr):
    ifaces = [i for i in os.listdir("/sys/class/net") if i != "lo"]
    sel = 0
    while True:
        stdscr.clear()
        stdscr.addstr(0,0,"Select Interface (Enter)  Q=Quit")
        for i, iface in enumerate(ifaces):
            attr = curses.A_REVERSE if i == sel else 0
            stdscr.addstr(2+i,2,iface,attr)
        stdscr.refresh()
        k = stdscr.getch()
        if k in (ord('q'), ord('Q')):
            return None
        if k == curses.KEY_UP and sel > 0: sel -= 1
        if k == curses.KEY_DOWN and sel < len(ifaces)-1: sel += 1
        if k in (10,13): return ifaces[sel]

# ================= RTP FOLLOW =================
def follow_rtp(stdscr, call):
    rx_bar = deque([0]*50, maxlen=50)
    tx_bar = deque([0]*50, maxlen=50)

    last_rx = call["rx"]
    last_tx = call["tx"]

    stdscr.nodelay(True)

    while True:
        rx_bar.append(1 if call["rx"] > last_rx else 0)
        tx_bar.append(1 if call["tx"] > last_tx else 0)

        last_rx = call["rx"]
        last_tx = call["tx"]

        stdscr.clear()
        stdscr.addstr(0,0,f"Monitor RTP — Call-ID: {call['callid']}")
        stdscr.addstr(1,0,"B=Back  Q=Quit")

        stdscr.addstr(3,0,"RX: " + "".join("#" if x else " " for x in rx_bar))
        stdscr.addstr(4,0,"TX: " + "".join("-" if x else " " for x in tx_bar))

        stats = f"RX:{call['rx']}  TX:{call['tx']}  LOSS:{call['loss']}"
        stdscr.addstr(6,0,stats)

        stdscr.refresh()
        k = stdscr.getch()
        if k in (ord('b'), ord('B')): return
        if k in (ord('q'), ord('Q')): sys.exit(0)
        time.sleep(0.08)

# ================= MAIN UI =================
def main_ui(stdscr, iface):
    sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(3))
    sock.bind((iface, 0))
    stdscr.nodelay(True)

    calls = {}
    selected = 0

    while True:
        try:
            frame,_ = sock.recvfrom(65535)
        except:
            frame = None

        if frame and frame[12:14] == b'\x08\x00':
            ip = frame[14:34]
            proto = ip[9]
            src_ip = socket.inet_ntoa(ip[12:16])
            dst_ip = socket.inet_ntoa(ip[16:20])

            if proto == 17:
                ihl = (ip[0]&0x0F)*4
                udp = frame[14+ihl:14+ihl+8]
                sport,dport = struct.unpack("!HH",udp[:4])
                data = frame[14+ihl+8:]

                # SIP
                if sport==SIP_PORT or dport==SIP_PORT:
                    txt = data.decode(errors="ignore")
                    if txt.startswith("INVITE"):
                        cid = sip_header(txt,"Call-ID")
                        calls[cid] = {
                            "callid": cid,
                            "from": sip_header(txt,"From"),
                            "to": sip_header(txt,"To"),
                            "src": f"{src_ip}:{sport}",
                            "dst": f"{dst_ip}:{dport}",
                            "rx": 0,
                            "tx": 0,
                            "loss": 0,
                            "last_seq": {}
                        }

                # RTP
                rtp = parse_rtp(data)
                if rtp:
                    seq,ts,ssrc = rtp
                    for call in calls.values():
                        if ssrc not in call["last_seq"]:
                            call["last_seq"][ssrc] = seq
                        else:
                            if seq > call["last_seq"][ssrc] + 1:
                                call["loss"] += seq - call["last_seq"][ssrc] - 1
                            call["last_seq"][ssrc] = seq
                        call["rx"] += 1

        # UI
        stdscr.clear()
        stdscr.addstr(0,0,"INVITE   SIP FROM               SIP TO                 SRC → DST                  STATUS")
        call_list = list(calls.values())

        for i, call in enumerate(call_list):
            attr = curses.A_REVERSE if i == selected else 0
            line = f"INVITE   {call['from'][:20]:20} {call['to'][:20]:20} {call['src']} → {call['dst']}  IN CALL"
            stdscr.addstr(2+i,0,line[:curses.COLS-1],attr)

        stdscr.refresh()

        k = stdscr.getch()
        if k in (ord('q'), ord('Q')): return
        if k == curses.KEY_UP and selected>0: selected-=1
        if k == curses.KEY_DOWN and selected<len(call_list)-1: selected+=1
        if k in (10,13) and call_list:
            follow_rtp(stdscr, call_list[selected])

# ================= ENTRY =================
def main():
    def wrapper(stdscr):
        curses.curs_set(0)
        iface = select_iface(stdscr)
        if iface:
            main_ui(stdscr, iface)
    curses.wrapper(wrapper)

if __name__ == "__main__":
    main()
