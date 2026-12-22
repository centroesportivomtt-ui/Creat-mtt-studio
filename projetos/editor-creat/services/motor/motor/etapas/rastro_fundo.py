"""O movimento da CÂMERA quadro a quadro, seguindo o fundo mesmo com gente andando na frente (22/12).

Os cantos mais fortes de um quadro de celular caem na estampa da camisa e na embalagem; o RANSAC em cima deles segue a maioria, que
é a pessoa. A estabilização firmava a camisa e balançava o lugar, e a conferência (que mede do mesmo jeito) achava bom. Usado pela
montagem (`montagem/planos.planejar_lk`) e pela conferência (`qa/estab_borda`). Só OpenCV em cinza pequeno (~5 ms por quadro)."""
from __future__ import annotations

import math

import numpy as np

GRADE_FUNDO = (8, 6)         # linhas x colunas da grade de cantos (fonte de pé): cantos em toda a imagem, não só na estampa
CANTOS_POR_CELA = 9
ROT_PASSO_MAX = 0.06         # rad num quadro acima disso é ajuste que não se sustenta, não giro
ESCALA_PASSO_MAX = 0.30      # log da escala num quadro (a lente do celular troca a 0,17 por quadro)
DENTRO_MIN = 0.30            # parte dos cantos que o movimento escolhido precisa explicar


class RastroFundo:
    """Cantos por cela de uma grade (não só os mais fortes da imagem), dois movimentos candidatos (RANSAC; e de novo no que o primeiro
    não explica) e fica o que cobre mais área, contando em dobro a beira do quadro (gente fica no meio) e a memória de quais celas
    eram fundo até aqui. `passos` = o caminho medido, um por quadro (None = sem medida)."""

    def __init__(self, cv2, gw: int, gh: int, centro: tuple | None = None, livre: np.ndarray | None = None):
        """`centro` = onde o deslocamento é medido (px do cinza); `livre` = máscara de onde não procurar cantos (texto do overlay)."""
        self.cv2, self.gw, self.gh = cv2, gw, gh
        self.mask = None if livre is None else (~livre).astype(np.uint8) * 255
        self.centro = centro if centro is not None else (gw / 2, gh / 2)
        self.nl, self.nc = GRADE_FUNDO if gh >= gw else GRADE_FUNDO[::-1]
        peso = np.ones((self.nl, self.nc))
        peso[0, :] = peso[:, 0] = peso[:, -1] = 2.0
        fundo = np.full((self.nl, self.nc), 0.8)             # de onde se parte: em cima e dos lados é fundo, no meio e embaixo é gente
        fundo[1:, 1:-1] = 0.3
        self.peso, self.fundo = peso, fundo
        self.passos: list = [(0.0,) * 4]
        self.criterio = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03)

    def _cantos(self, g):
        ch, cw, out = self.gh / self.nl, self.gw / self.nc, []
        for i in range(self.nl):
            for j in range(self.nc):
                y, x = int(i * ch), int(j * cw)
                y1, x1 = int((i + 1) * ch), int((j + 1) * cw)
                p = self.cv2.goodFeaturesToTrack(g[y:y1, x:x1], CANTOS_POR_CELA, 0.03, 5, mask=None if self.mask is None else self.mask[y:y1, x:x1])
                if p is not None:
                    out.append(p.reshape(-1, 2) + (x, y))
        return np.concatenate(out).astype(np.float32).reshape(-1, 1, 2) if out else None

    def _nota(self, celas, n_celas):
        """Quanto da imagem o movimento explica: soma, por cela com cantos, da parte explicada x beira x memória de fundo."""
        m = np.zeros_like(self.peso)
        np.add.at(m, celas, 1.0)
        frac = np.divide(m, n_celas, out=np.zeros_like(m), where=n_celas > 0)
        return float((frac * self.peso * (0.1 + self.fundo)).sum()), frac

    def _valor(self, M) -> tuple | None:
        rot, ls = math.atan2(M[1, 0], M[0, 0]), math.log(max(1e-6, math.hypot(M[0, 0], M[1, 0])))
        if abs(rot) > ROT_PASSO_MAX or abs(ls) > ESCALA_PASSO_MAX:
            return None
        cx, cy = self.centro
        c = M @ np.array([cx, cy, 1.0])
        return float(c[0] - cx), float(c[1] - cy), rot, ls

    def passo(self, prev, g) -> tuple | None:
        """(dx, dy no centro, giro, log da escala) de `prev` para `g`, em px do cinza; guarda em `passos`. None = sem medida que
        se sustente."""
        m = self._medir(prev, g)
        self.passos.append(m)
        return m

    def _medir(self, prev, g) -> tuple | None:
        cv2 = self.cv2
        pts = self._cantos(prev)
        if pts is None or len(pts) < 12:
            return None
        q, st, _ = cv2.calcOpticalFlowPyrLK(prev, g, pts, None, winSize=(21, 21), maxLevel=4, criteria=self.criterio)
        ok = st.ravel() == 1
        a, b = pts[ok].reshape(-1, 2), q[ok].reshape(-1, 2)
        if len(a) < 12:
            return None
        cel = (np.clip((a[:, 1] * self.nl / self.gh).astype(int), 0, self.nl - 1), np.clip((a[:, 0] * self.nc / self.gw).astype(int), 0, self.nc - 1))
        n_celas = np.zeros_like(self.peso)
        np.add.at(n_celas, cel, 1.0)
        achou, resta = [], np.ones(len(a), bool)
        for _ in range(2):
            idx = np.flatnonzero(resta)
            if len(idx) < max(12, 0.12 * len(a)):
                break
            M, dentro = cv2.estimateAffinePartial2D(a[idx], b[idx], method=cv2.RANSAC, ransacReprojThreshold=1.2, maxIters=600)
            if M is None:
                break
            dd = idx[dentro.ravel() == 1]
            nota, frac = self._nota((cel[0][dd], cel[1][dd]), n_celas)
            achou.append((nota, len(dd), M, frac))
            resta[dd] = False
        if not achou:
            return None
        _, _, M, frac = max(achou, key=lambda x: x[0])
        if max(n for _, n, _, _ in achou) < DENTRO_MIN * len(a):   # nada explica a imagem (corte da fonte, borrão)
            return None
        tem = n_celas > 0
        self.fundo[tem] = 0.8 * self.fundo[tem] + 0.2 * frac[tem]
        return self._valor(M)
