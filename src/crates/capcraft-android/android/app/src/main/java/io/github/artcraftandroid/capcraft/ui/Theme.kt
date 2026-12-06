package io.github.artcraftandroid.capcraft.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import io.github.artcraftandroid.capcraft.R
import androidx.compose.ui.unit.sp

/** UP DUB+ Studio's palette: the site's near-black surfaces with its red accent. */
object Palette {
    val Black = Color(0xFF070709)
    /** The editor's chrome: top bar, timeline and dock. */
    val Chrome = Color(0xFF0A0A0C)
    /** Panels and sheets over the editor. */
    val Panel = Color(0xFF18181F)
    /** Cards and raised rows. */
    val Card = Color(0xFF20202A)
    val CardPressed = Color(0xFF2A2A36)
    val Divider = Color(0xFF2A2A33)
    val Accent = Color(0xFFE8001C)
    /** Words on the accent: the Export button's dark ink. */
    val OnAccent = Color(0xFFFFFFFF)
    /** The editor's top part: top bar, preview surround and play bar. */
    val EditorTop = Color(0xFF0D0D11)
    /** The timeline and the bottom bar under it. */
    val Timeline = Color(0xFF13131A)
    /** The bottom bar while a clip is selected, and the panels. */
    val DockSelected = Color(0xFF20202A)
    /** The back button of a bottom bar level. */
    val DockBack = Color(0xFF34343F)
    /** Labels and icons in the bottom bar. */
    val DockText = Color(0xFFD8D8E0)
    /** The resolution chip in the top bar. */
    val Chip = Color(0xFF20202A)
    /** The "add audio" / "add text" rows and their tiles. */
    val HintRow = Color(0xFF18181F)
    val HintIcon = Color(0xFF6B6B78)
    val Text = Color(0xFFFFFFFF)
    val TextSecondary = Color(0xFF9A9AA6)
    val TextTertiary = Color(0xFF6B6B78)
    val Disabled = Color(0xFF4D4D58)
    /** Timeline clip colours by row. */
    val TextClip = Color(0xFFE67300)
    /** Captions, a lighter amber than titles. */
    val CaptionClip = Color(0xFFDA9208)
    val EffectClip = Color(0xFF7E61EE)
    val FilterClip = Color(0xFFE36BBF)
    val StickerClip = Color(0xFFDCB108)
    val AudioClip = Color(0xFF7A1020)
    /** Beat marks on sound clips. */
    val Beat = Color(0xFFFFD60A)
    val AudioWave = Color(0xFFFF3347)
    val OverlayClip = Color(0xFF22222B)
    val Danger = Color(0xFFFF4D4F)
}

/** The site's display face, Bebas Neue, for titles. */
val Display = FontFamily(Font(R.font.bebas_neue))

object Type {
    val Title = TextStyle(color = Palette.Text, fontFamily = Display, fontSize = 21.sp, letterSpacing = 1.sp)
    val Body = TextStyle(color = Palette.Text, fontSize = 14.sp)
    val BodyStrong = TextStyle(color = Palette.Text, fontSize = 14.sp, fontWeight = FontWeight.Medium)
    val Small = TextStyle(color = Palette.TextSecondary, fontSize = 12.sp)
    val Tiny = TextStyle(color = Palette.TextSecondary, fontSize = 12.sp)
    val DockLabel = TextStyle(color = Palette.Text, fontSize = 12.sp)
}

@Composable
fun CapCraftTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Palette.Accent,
            onPrimary = Palette.OnAccent,
            background = Palette.Black,
            surface = Palette.Panel,
            onSurface = Palette.Text,
            onBackground = Palette.Text,
        ),
        content = content,
    )
}
