<!-- Writer: Abdelhamid Ghannam (M3) · Project 2 draft 1, 29 Dec 2026 -->

### 3.6.7 Packet Loss between Drones (B8)

**Problem.** Before B8, whether a drone heard a message was a fixed placeholder probability, independent of distance. So the ACKs, resends and labels of Section 3.4 did not follow the radio link. B8 decides, for every message and every receiving node, whether that node decodes it. It changes only who hears what, never the recorded IQ.

**Algorithm 3.10:**

1. Compute the symbol SNR at the receiving node $B$ for a message from node $A$ (link budget):

$$\frac{E_s}{N_0} = P_{\mathrm{tx}} - PL_{AB}(d_{AB}) + S_{AB} + F_{AB} - \left(-174 + 10 \log_{10} R_s + NF\right) \qquad (3.7)$$

where $d_{AB}$ comes from the B1 positions, $PL_{AB}$ is free-space loss at 1 m plus $10 n \log_{10} d$, $S_{AB}$ is the B2 shadowing of the link (the same in both directions), $F_{AB}$ the B3 fading power, and $R_s = f_s / \mathrm{sps} = 3$ Msymbol/s.

2. Compute the per-decision error of coherent QPSK: $p = Q\left(\sqrt{E_s/N_0}\right)$ [19]. The in-phase (I) and quadrature (Q) decisions of a symbol are wrong independently with probability $p$.
3. Account for our bit mapping, which is not Gray-coded (00 → 1+j, 01 → −1+j, 10 → −1−j, 11 → 1−j; Section 3.3). Bit $b_0$ is wrong when the Q decision is wrong; bit $b_1$ is wrong when exactly one of I and Q is wrong. So $P(b_0 \text{ wrong}) = p$, $P(b_1 \text{ wrong}) = 2p(1-p)$, and the bit error rate is $1.5p - p^2$, instead of $p$ for a Gray mapping.
4. Account for our receiver (Section 3.3). It accepts the 26-bit preamble with at most 3 wrong bits, majority-votes the 7 header copies and the $N$ body copies ($N$ = 7–15 by message type), then checks the CRC-16. The copies of one bit lie in different symbols, so they are independent; the two bits of one symbol position are not. The decoding probability is therefore

$$P_{\mathrm{ok}} = P_{\mathrm{pre}}(p) \cdot P_{\mathrm{vote}}(p, 7)^{8} \cdot P_{\mathrm{vote}}(p, N)^{n_{\mathrm{body}}/2} \qquad (3.8)$$

where $P_{\mathrm{pre}}$ is the probability of at most 3 wrong preamble bits (a sum over the 13 symbols, each with 0, 1 or 2 wrong bits with probabilities $(1-p)^2$, $p$ and $p(1-p)$), and $P_{\mathrm{vote}}(p, n)$ is the probability that both majority-voted bits of one symbol position are right. It is computed exactly by counting, over the $n$ copies, the four outcomes per copy (both right, only I wrong, only Q wrong, both wrong). The packet error rate is $1 - P_{\mathrm{ok}}$; the 2⁻¹⁶ errors the CRC might miss are neglected.

5. Draw a uniform number per message and receiver; the message is heard when the draw is at least the packet error rate. A command that is not heard, or whose ACK is not heard, is resent by the rules of Section 3.4.3.

Table 3.5: Parameters of B8.

| Parameter | Value | Source |
|---|---|---|
| Transmit power (e.i.r.p.) | 16 dBm | ETSI EN 300 328: at most 20 dBm and 10 dBm/MHz [20]; 10 dBm/MHz × 4.05 MHz occupied bandwidth = 16 dBm |
| Noise figure $NF$ | 8 dB (conservative) | USRP B200/B210: below 8 dB [21]; AD9361: 3 dB at 2.4 GHz [22] |
| Drone-to-drone exponent $n$ | 2.0 (free space) | "similar to free space" [14]; measured 2.27–2.72 at 50–10 m altitude [16] (range test) |
| Symbol rate $R_s$ | 3 Msymbol/s | Section 3.3 ($f_s$ = 60 MS/s, sps = 20) |

With these values $E_s/N_0$ is 37.0 dB at 100 m and 17.0 dB at 1 km, while the packet error rate reaches 50 % only at about 2–4 dB. So in free space, with the legal transmit power, a swarm link loses 1 % of its packets only beyond about 3.1 km with the default values (1.6 km at 10 dBm). Losses come from shadowing and fading or from longer distances. In the range test, the low-altitude exponent $n = 2.72$ [16] moves the 1 % loss point to 220–800 m, inside swarm distances. This is reported as a result; the parameters were not changed to produce losses.

**Validation** (gate report B8, validator Member 1):

- V1, formula pieces. The preamble term matches a brute-force enumeration and the voting term a simulation of its definition. Over 10⁶ simulated bits at 4 dB, the bit error rate of our mapping matches $1.5p - p^2$ and not the Gray value $p$.
- V1, against the real decoder. For each of the five message types and $E_s/N_0$ = 1, 3 and 5 dB, 4,000 real messages were built, mapped with our QPSK constellation, passed through Gaussian noise, decided and decoded by the project's own decoder. In all 15 cells the decoded share lies inside the 99.9 % binomial interval of Equation 3.8.
- V4b, wrong model must fail. A formula that assumes a Gray mapping (independent bits with error $p$) fails for every message type. So Member 2's remark that the mapping is not Gray-coded matters for the packet error rate, not only for the bit error rate.
- V1, in the traffic simulation. At a forced test point (transmit power −18 dBm, 40 runs of 2 s), 341 of 469 commands were acknowledged on the first try, against 333.2 ± 5.5 expected from Equation 3.8 for both the command and its ACK (z = 1.4); 290 resends followed.
- V4, negative control. With B8 off, all 469 commands are acknowledged on the first try (z = 24.8): the check fails, as it must.

### 3.6.8 Scenario Presets

A scenario is a small configuration file merged over the base configuration. It may use only values inside the validated ranges of each layer; a preset outside them would be called a stress test, never realistic. Three presets combine the layers of this section:

Table 3.6: Scenario presets.

| Preset | Distance (B1) | Shadowing (B2) | Fading (B3) | Echoes (B4) | Packet loss (B8) |
|---|---|---|---|---|---|
| open_field | two-ray, medium dry ground | 2.8 dB (open-field measurement [14]) | off | off | on |
| countryside | RMa-AV [9] | from altitude, RMa-AV (2.4–3.7 dB) | Rician, K = 15 dB [9] | 10 ns RMS (LOS) [9] | on |
| city | UMa-AV [9] | from altitude, UMa-AV (2.1–3.8 dB) | Rician, K = 10 dB [9] | 30 ns RMS (NLOS) [9] | on |

The values come from 3GPP TR 36.777 [9]: K = 15 dB is its fixed value for aerial links, and 10 dB its value for blocked links; the delay spreads are those of its clear-view and blocked aerial links. In open_field, fading and echoes stay off, because the two-ray model already contains the ground reflection and would count it twice (the configuration refuses this combination). The city preset is line-of-sight for distance and shadowing. Below 100 m altitude, TR 36.777 gives urban aerial links a line-of-sight probability below one [9], so this part of the preset is optimistic; the fading and echoes use the blocked-link values to make up for part of it. Both points are stated limitations.

**Validation.** A test loads every preset and checks that every value lies inside the range its layer was validated for: the shadowing spread inside the published range, K inside 7–20 dB (B3-e), the delay spread inside 10–150 ns and never K = 15 dB together with 100–150 ns (B4-f), and no fading or echoes with two-ray distance. A second test runs every preset end to end through the message chain and checks that the fading value is logged when fading is on.
