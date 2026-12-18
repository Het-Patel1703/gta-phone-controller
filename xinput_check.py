import ctypes, time


class GP(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ushort), ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte),
                ("lx", ctypes.c_short), ("ly", ctypes.c_short), ("rx", ctypes.c_short), ("ry", ctypes.c_short)]


class ST(ctypes.Structure):
    _fields_ = [("pkt", ctypes.c_ulong), ("gp", GP)]


x = ctypes.windll.xinput1_4
print("Touch the phone now (move joystick / press buttons) for ~6 seconds...")
seen = {}
t0 = time.time()
while time.time() - t0 < 6:
    for i in range(4):
        s = ST()
        r = x.XInputGetState(i, ctypes.byref(s))
        if r == 0:
            g = s.gp
            seen[i] = (s.pkt, g.b, g.lt, g.rt, g.lx, g.ly, g.rx, g.ry)
    time.sleep(0.05)
if not seen:
    print("NO XInput controller found in slots 0-3")
for i, v in seen.items():
    print(f"slot {i}: packet={v[0]} buttons={v[1]:#06x} LT={v[2]} RT={v[3]} LS=({v[4]},{v[5]}) RS=({v[6]},{v[7]})")
