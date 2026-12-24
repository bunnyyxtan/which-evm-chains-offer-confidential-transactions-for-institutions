"""Tiny keccak-256, so nothing needs installing. Self-check below."""
def keccak256(b):
    M=(1<<64)-1; rol=lambda x,n:((x<<n)|(x>>(64-n)))&M if n else x
    RC=[]; r=1
    for _ in range(24):
        c=0
        for j in range(7):
            if r&1: c^=1<<((1<<j)-1)
            r=(r<<1)^((r>>7)*0x171)
        RC.append(c)
    A=[[0]*5 for _ in range(5)]; p=bytearray(b)+b'\x01'; p+=b'\0'*(-len(p)%136); p[-1]|=0x80
    for o in range(0,len(p),136):
        for i in range(17): A[i%5][i//5]^=int.from_bytes(p[o+8*i:o+8*i+8],'little')
        for c in RC:
            C=[A[x][0]^A[x][1]^A[x][2]^A[x][3]^A[x][4] for x in range(5)]
            D=[C[x-1]^rol(C[(x+1)%5],1) for x in range(5)]
            A=[[A[x][y]^D[x] for y in range(5)] for x in range(5)]
            x,y,cur=1,0,A[1][0]
            for t in range(24):
                x,y=y,(2*x+3*y)%5; cur,A[x][y]=A[x][y],rol(cur,(t+1)*(t+2)//2%64)
            A=[[A[x][y]^(~A[(x+1)%5][y]&M&A[(x+2)%5][y]) for y in range(5)] for x in range(5)]
            A[0][0]^=c
    return b''.join(A[i%5][i//5].to_bytes(8,'little') for i in range(4))
sel=lambda s:'0x'+keccak256(s.encode())[:4].hex()
assert sel('transfer(address,uint256)')=='0xa9059cbb' and sel('balanceOf(address)')=='0x70a08231'
