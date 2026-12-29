package cz.czechcore.app;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import org.junit.Test;

public final class ProtectedTextTest {
    @Test
    public void acceptsCorrectionThatKeepsTechnicalLiterals() {
        assertTrue(ProtectedText.isSafe(
                "Projekt CzechCore použival verzi v1.2.3.",
                "Projekt CzechCore používal verzi v1.2.3."));
    }

    @Test
    public void rejectsChangedEmailAndVersion() {
        assertFalse(ProtectedText.isSafe(
                "Kontakt majkey25@example.cz, verze v1.2.3.",
                "Kontakt majkey25@ example. cz, verze v1. 2. 3."));
    }

    @Test
    public void checksCompleteLiteralOccurrences() throws IOException {
        try (BufferedReader cases = new BufferedReader(new InputStreamReader(
                getClass().getResourceAsStream("/protected_literals.tsv"), StandardCharsets.UTF_8))) {
            String line = cases.readLine();
            assertNotNull("Missing protected text cases", line);
            do {
                String[] fields = line.split("\t", -1);
                assertEquals(line, 3, fields.length);
                assertTrue(line, fields[0].equals("accept") || fields[0].equals("reject"));
                assertEquals(line, fields[0].equals("accept"),
                        ProtectedText.isSafe(fields[1], fields[2]));
            } while ((line = cases.readLine()) != null);
        }
    }

    @Test
    public void rejectsCodeTokenExtensions() {
        assertFalse(ProtectedText.isSafe("Použij C++.", "Použij C++20."));
        assertFalse(ProtectedText.isSafe("Projekt CzechCore.", "Projekt CzechCoreTest."));
    }
}
