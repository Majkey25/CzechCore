package cz.czechcore.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.text.InputType;
import android.view.inputmethod.EditorInfo;
import org.junit.Test;

public final class ImeTextPolicyTest {
    @Test
    public void extractsOnlyCurrentSentenceAndKeepsTrailingSpace() {
        ImeTextPolicy.Window window =
                ImeTextPolicy.currentSentence("Dřív bylo dobře. Když přišel domů šel spát. ");

        assertEquals("Když přišel domů šel spát.", window.text());
        assertEquals(" ", window.trailing());
    }

    @Test
    public void keepsEmojiInTheExactUtf16Window() {
        ImeTextPolicy.Window window = ImeTextPolicy.currentSentence("Hotovo. 👨‍👩‍👧 přišly domů");

        assertEquals("👨‍👩‍👧 přišly domů", window.text());
        assertEquals("", window.trailing());
    }

    @Test
    public void keepsTheWholeUrlForValidation() {
        ImeTextPolicy.Window window =
                ImeTextPolicy.currentSentence("Hotovo. Viz https://x.cz/docs?q=čaj. ");

        assertEquals("Viz https://x.cz/docs?q=čaj.", window.text());
        assertEquals(" ", window.trailing());
        assertEquals("Další.", ImeTextPolicy.currentSentence("Viz https://x.cz/a. Další.").text());
    }

    @Test
    public void skipsTheTailOfAUrlCutByTheContextLimit() {
        String context = "https://x.cz/" + "a".repeat(484) + " Pokračuj.";
        assertEquals("Pokračuj.", ImeTextPolicy.currentSentence(context).text());
    }

    @Test
    public void clippedUrlCannotMakeTheNextWordLookRepeated() {
        String text = "https://x.cz/" + "a".repeat(512) + "?je je platný. ";
        ImeTextPolicy.Window window =
                ImeTextPolicy.currentSentence(text.substring(text.length() - 512));

        assertNull(ImeTextPolicy.automaticRepair(window.text()));
        assertEquals("je platný.", window.text());
        assertEquals(" ", window.trailing());
    }

    @Test
    public void countsTrailingSpacesWhenCheckingForAClippedFirstToken() {
        String tail = "example.cz cz funguje.";
        String spaces = " ".repeat(512 - tail.length());
        ImeTextPolicy.Window window = ImeTextPolicy.currentSentence(tail + spaces);

        assertNull(ImeTextPolicy.automaticRepair(window.text()));
        assertEquals("cz funguje.", window.text());
        assertEquals(spaces, window.trailing());
    }

    @Test
    public void keepsCorrectionsAfterAClippedToken() {
        String text = "https://x.cz/" + "a".repeat(512) + "?je už neplatí. To je je problém.";
        ImeTextPolicy.Window window =
                ImeTextPolicy.currentSentence(text.substring(text.length() - 512));

        assertEquals("To je je problém.", window.text());
        assertEquals("To je problém.", ImeTextPolicy.automaticRepair(window.text()));
    }

    @Test
    public void keepsAnEarlierFilePathOutOfTheNextSentence() {
        assertEquals("Další.", ImeTextPolicy.currentSentence("Viz C:\\Data\\text.txt. Další.").text());
    }

    @Test
    public void fileExtensionCannotMakeTheNextWordLookRepeated() {
        ImeTextPolicy.Window window =
                ImeTextPolicy.currentSentence("Hotovo. Spusť run.sh sh prosím. ");

        assertNull(ImeTextPolicy.automaticRepair(window.text()));
        assertEquals("Spusť run.sh sh prosím.", window.text());
        assertEquals(" ", window.trailing());
    }

    @Test
    public void stillRepairsRepeatedWordsAfterFilenames() {
        ImeTextPolicy.Window window = ImeTextPolicy.currentSentence("Viz příklad.tar.gz gz gz níže.");

        assertEquals("Viz příklad.tar.gz gz níže.", ImeTextPolicy.automaticRepair(window.text()));
        assertEquals("To je je problém.",
                ImeTextPolicy.currentSentence("Spusť run.sh. To je je problém.").text());
    }

    @Test
    public void disablesInferenceForPasswordsAndNoLearningFields() {
        assertFalse(ImeTextPolicy.allowsCorrection(
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD, 0));
        assertFalse(ImeTextPolicy.allowsCorrection(
                InputType.TYPE_CLASS_TEXT,
                EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING));
        assertFalse(ImeTextPolicy.allowsCorrection(
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI, 0));
        assertFalse(ImeTextPolicy.allowsCorrection(
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS, 0));
        assertTrue(ImeTextPolicy.allowsCorrection(
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, 0));
    }

    @Test
    public void automaticModeOnlyAcceptsExactAdjacentDuplicateRemoval() {
        assertEquals("To je problém.", ImeTextPolicy.automaticRepair("To je je problém."));
        assertNull(ImeTextPolicy.automaticRepair("Viz https://x.cz/a https://x.cz/a dál."));
        assertNull(ImeTextPolicy.automaticRepair("Použij C++ C++ dnes."));
        assertNull(ImeTextPolicy.automaticRepair("Když přišel domů šel spát."));
        assertTrue(ImeTextPolicy.isAutoSafe("To je je problém.", "To je problém."));
        assertFalse(ImeTextPolicy.isAutoSafe(
                "Když přišel domů šel spát.", "Když přišel domů, šel spát."));
        assertFalse(ImeTextPolicy.isAutoSafe("Muži přišly domů.", "Muži přišli domů."));
    }

    @Test
    public void staleSourceMustStillMatchBeforeCursor() {
        ImeTextPolicy.Window window = new ImeTextPolicy.Window("Muži přišly domů.", " ");

        assertTrue(ImeTextPolicy.matches("Text. Muži přišly domů. ", window));
        assertFalse(ImeTextPolicy.matches("Text. Muži přišly rychle domů. ", window));
    }
}
