package cool.qwq.djicellular.core

import cool.qwq.djicellular.sms.PduCodec
import cool.qwq.djicellular.vpn.RndisProtocol
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DjiCoreTest {

    @Test
    fun strictDjiIdentityFilter() {
        assertTrue(DjiAtParser.isAllowedDjiDevice(0x2CA3, 0x4006))
        assertTrue(DjiAtParser.isAllowedDjiDevice(0x2C7C, 0x0125, firmware = "QDC507GLEFM21"))
        assertFalse(DjiAtParser.isAllowedDjiDevice(0x2C7C, 0x0125, model = "EC20F", firmware = "EC20CEFAGR06A14M4G"))
        assertFalse(DjiAtParser.isAllowedDjiDevice(0x2C7C, 0x0125))
    }

    @Test
    fun parsesAtResponses() {
        val (csq, dbm, bars) = DjiAtParser.parseCsq("+CSQ: 22,99\r\nOK")
        assertEquals(22, csq)
        assertEquals(-69, dbm)
        assertEquals(4, bars)
        assertEquals(DjiUsbNetMode.RNDIS, DjiAtParser.parseUsbNetMode("+QCFG: \"usbnet\",1\r\nOK"))
        assertEquals("中国移动", DjiAtParser.parseCarrier("+COPS: 0,2,\"46000\",7\r\nOK"))
        assertEquals("3gnet", DjiAtParser.resolveAutoApn("中国联通"))
        val (otp, src) = DjiAtParser.extractOtp("【测试】您的验证码 123456，5分钟内有效")
        assertEquals("123456", otp)
        assertEquals("测试", src)
    }

    @Test
    fun pduSubmitAndRndisFraming() {
        val (pdu, len) = PduCodec.encodeSubmitPdu("+8600000000000", "你好 DJI")
        assertTrue(pdu.startsWith("001100"))
        assertTrue(len > 0)

        val eth = ByteArray(20) { it.toByte() }
        val wrapped = RndisProtocol.wrapEthernetPacket(eth)
        val unwrapped = RndisProtocol.unwrapEthernetPacket(wrapped)
        assertNotNull(unwrapped)
        assertArrayEquals(eth, unwrapped)
    }
}
