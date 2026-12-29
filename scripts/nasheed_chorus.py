import sys, numpy as np, librosa
def find(path, L):
    y, sr = librosa.load(path, sr=22050, mono=True)
    hop = 2048
    ch = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=hop)
    mf = librosa.feature.mfcc(y=y, sr=sr, hop_length=hop, n_mfcc=13)
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    F = np.vstack([ch / (np.linalg.norm(ch, axis=0) + 1e-9), 0.3 * (mf - mf.mean(1, keepdims=True)) / (mf.std(1, keepdims=True) + 1e-9) / 6])
    F = F / (np.linalg.norm(F, axis=0) + 1e-9)
    fps = sr / hop; n = F.shape[1]; W = int(L * fps)
    S = F.T @ F
    best = []
    for s in range(int(8 * fps), n - W - int(20 * fps), int(fps / 2)):
        rep = 0
        for t in range(0, n - W, int(fps / 2)):
            if abs(t - s) < W: continue
            rep = max(rep, np.mean(np.diag(S[s:s + W, t:t + W])))
        e = rms[s:s + W].mean()
        best.append((s, rep, e))
    b = np.array(best)
    rep = (b[:, 1] - b[:, 1].min()) / (np.ptp(b[:, 1]) + 1e-9)
    en = (b[:, 2] - b[:, 2].min()) / (np.ptp(b[:, 2]) + 1e-9)
    sc = 0.6 * rep + 0.4 * en
    i = int(np.argmax(sc)); s = int(b[i, 0])
    # сдвиг к началу фразы: минимум громкости за 2 с до старта
    lo = max(0, s - int(2 * fps)); s2 = lo + int(np.argmin(rms[lo:s + 1]))
    return s2 / fps, sc[i], len(y) / sr
for p, L in zip(sys.argv[1::2], sys.argv[2::2]):
    st, sc, d = find(p, float(L))
    print(f"{p} start={st:.1f} score={sc:.2f} dur={d:.0f}")
