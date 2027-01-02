<!-- Writer: (M4) · Reviewer: (M2) · 1 Jan 2027 -->
## 2.4 Comparison of Related Work and the Research Gap

The studies discussed in the previous sections approach the problem from different perspectives. Some focus on identifying drones from received RF signals, while others provide data from several operating drones or generate signals for controlled experiments. Table 2.1 compares these resources in terms of the recorded or generated data, the recognition task and the information available about communication between drones.

Table 2.1: Comparison of related work

| **Study or resource** | **RF data and setup** | **Task and labels** | **Relevance and limitations** |
| ------------------ | ----------------- | ----------------- | --------------------- |
| DroneRF [28], [1] | Measured signals of individual drones and background activity. | Drone presence, model and operating-mode classification. | Provides reference data for drone identification, but the reported tasks do not identify messages exchanged between drones. |
| DroneDetect [30], [2] | Measured UAV signals, including recordings with concurrent Bluetooth and Wi-Fi interference. | Drone detection and classification under different interference conditions. | Provides the real source recordings used in our project. The published recognition tasks do not identify directed messages between drones. |
| VTI_DroneSET_FFT [31], [32] | Indoor recordings of one, two and three operating drones in the 2.4 and 5.8 GHz bands. | Uses short-time Fourier transform and deep learning to classify the number of active drones. | Shows that measured multi-drone RF mixtures exist. Counting active drones is different from identifying messages between them. |
| DRFF-R2 [33] | Measured mixtures of concurrently transmitting drones. | Device-combination labels and signal-processing tasks, including separation. | Supports multi-emitter analysis. The documented combination labels do not establish the intended recipient or type of a message. |
| UAVSig [29] | Measured drone transmissions, including drones of the same model. | Transmission detection and individual RF fingerprinting. | Distinguishes emitters; transmitter identity alone does not establish the intended destination of a message. |
| RadioML 2016.10A [35], [36] | Synthetic RF signals at controlled modulation and signal-to-noise settings. | Modulation classification. | Provides controlled signal labels rather than drone-specific communication annotations. |
| Sig53 / TorchSig [37] | Synthetic narrowband signals and a signal-generation toolkit. | Signal classification and controlled RF data augmentation. | Useful for RF signal learning, but not designed around exchanges between drone nodes. |

Communication and channel studies address complementary aspects of the problem. A hybrid time-division and contention-based protocol for robotic applications uses reserved slots to support delay-sensitive traffic while accommodating other traffic [26]. Research on air-to-air and air-to-space propagation also describes how link distance, flight conditions and surrounding terrain affect the radio channel [24]. These studies help explain why message timing and channel behaviour are important when constructing RF data, but they address different research tasks from the message-level annotation required here.

### 2.4.1 Research Gap

The main limitation for our research is not the absence of datasets containing multiple drones. Such datasets already exist [31]–[33]. The reviewed resources identify active drones, individual transmitters or signal classes. These annotations do not necessarily provide the complete message-level ground truth required for our research, including the sender, intended destination, message type and occupied sample interval.

For our research, the received signal needs to include synthetic inter-drone messages with known timing, sender, intended destination and message type. We therefore combine measured single-drone recordings and insert synthetic messages under controlled conditions. The recorded activities may overlap. Joint gaps are intervals in which neither recording's activity mask indicates activity. Under time-division multiple access (TDMA) scheduling, slots are assigned to the inserted messages within these gaps, not to the original drone recordings. The one-real background mode retains measured background samples in the gaps. Each inserted message has an associated sender, intended destination (including broadcast), message type and occupied sample interval.

This approach provides labeled RF examples for reproducible experiments on communication detection. It does not produce recordings of a real operational swarm or demonstrate that an intended recipient has received the inserted message over the air. The realism of the generated signals and the validity of the experiments must be evaluated separately, using the methodology introduced in Chapter 3.
