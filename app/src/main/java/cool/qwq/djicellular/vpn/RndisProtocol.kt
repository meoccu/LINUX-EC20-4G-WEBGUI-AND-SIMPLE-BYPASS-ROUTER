package cool.qwq.djicellular.vpn

import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Pure Kotlin RNDIS message framing & Ethernet/IPv4/DHCP helpers for userspace USB data tunneling.
 * Free of android.* imports so it can be shared with future non-Android targets.
 */
object RndisProtocol {
    const val MSG_PACKET = 0x00000001
    const val MSG_INITIALIZE = 0x00000002
    const val MSG_INITIALIZE_CMPLT = 0x80000002.toInt()
    const val MSG_HALT = 0x00000003
    const val MSG_SET = 0x00000005
    const val MSG_KEEPALIVE = 0x00000008

    const val OID_GEN_CURRENT_PACKET_FILTER = 0x0001010E
    const val PACKET_FILTER_ALL = 0x0000000B // DIRECTED | MULTICAST | BROADCAST

    fun buildInitialize(requestId: Int, maxTransferSize: Int = 16384): ByteArray {
        val buf = ByteBuffer.allocate(24).order(ByteOrder.LITTLE_ENDIAN)
        buf.putInt(MSG_INITIALIZE)
        buf.putInt(24)
        buf.putInt(requestId)
        buf.putInt(1) // Major version
        buf.putInt(0) // Minor version
        buf.putInt(maxTransferSize)
        return buf.array()
    }

    fun buildSetPacketFilter(requestId: Int, filter: Int = PACKET_FILTER_ALL): ByteArray {
        val buf = ByteBuffer.allocate(32).order(ByteOrder.LITTLE_ENDIAN)
        buf.putInt(MSG_SET)
        buf.putInt(32)
        buf.putInt(requestId)
        buf.putInt(OID_GEN_CURRENT_PACKET_FILTER)
        buf.putInt(4) // InformationBufferLength
        buf.putInt(20) // InformationBufferOffset (relative to RequestId field)
        buf.putInt(0) // DeviceVcHandle
        buf.putInt(filter)
        return buf.array()
    }

    fun wrapEthernetPacket(ethFrame: ByteArray): ByteArray {
        val headerSize = 44
        val buf = ByteBuffer.allocate(headerSize + ethFrame.size).order(ByteOrder.LITTLE_ENDIAN)
        buf.putInt(MSG_PACKET)
        buf.putInt(headerSize + ethFrame.size)
        buf.putInt(36) // DataOffset relative to byte 8
        buf.putInt(ethFrame.size)
        // Remaining 28 bytes are zeroed (OOB/PerPacketInfo)
        buf.position(headerSize)
        buf.put(ethFrame)
        return buf.array()
    }

    fun unwrapEthernetPacket(rndisFrame: ByteArray): ByteArray? {
        if (rndisFrame.size < 44) return null
        val buf = ByteBuffer.wrap(rndisFrame).order(ByteOrder.LITTLE_ENDIAN)
        if (buf.int != MSG_PACKET) return null
        val msgLen = buf.int
        val dataOffset = buf.int
        val dataLen = buf.int
        val start = 8 + dataOffset
        if (dataLen <= 0 || start < 44 || start + dataLen > rndisFrame.size || msgLen > rndisFrame.size) {
            return null
        }
        return rndisFrame.copyOfRange(start, start + dataLen)
    }

    fun buildIpv4EthernetFrame(dstMac: ByteArray, srcMac: ByteArray, ipv4Packet: ByteArray): ByteArray {
        val out = ByteArray(14 + ipv4Packet.size)
        System.arraycopy(dstMac, 0, out, 0, 6)
        System.arraycopy(srcMac, 0, out, 6, 6)
        out[12] = 0x08
        out[13] = 0x00
        System.arraycopy(ipv4Packet, 0, out, 14, ipv4Packet.size)
        return out
    }

    fun extractIpv4FromEthernet(ethFrame: ByteArray): ByteArray? {
        if (ethFrame.size < 34) return null
        val etherType = ((ethFrame[12].toInt() and 0xFF) shl 8) or (ethFrame[13].toInt() and 0xFF)
        if (etherType != 0x0800) return null
        return ethFrame.copyOfRange(14, ethFrame.size)
    }
}
