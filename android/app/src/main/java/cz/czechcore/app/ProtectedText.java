package cz.czechcore.app;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.BitSet;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class ProtectedText {
    private static final String TRAILING_PUNCTUATION = ".,;:!?…";
    private static final String URL_DELIMITERS = "\"„“‚‘«»<>{}”’";
    // The host JVM's default \w misses Czech letters.
    private static final String WORD_START = "(?<![\\p{L}\\p{N}_])";
    private static final String WORD_END = "(?![\\p{L}\\p{N}_])";
    private static final Pattern URL_SCHEME =
            Pattern.compile(WORD_START + "https?://", Pattern.CASE_INSENSITIVE);
    private static final Pattern[] PATTERNS = {
            Pattern.compile("(?<![\\p{L}\\p{N}_.+-])[\\p{L}\\p{N}_.+-]+@"
                    + "[\\p{L}\\p{N}_-]+(?:\\.[\\p{L}\\p{N}_-]+)+(?![\\p{L}\\p{N}_-])"),
            Pattern.compile(WORD_START + "[A-Za-z]:\\\\[^\\r\\n\\t<>\"|?*]+"),
            // Exclude vowels and syllabic r/l so "doma.je" and "např.vlk" can split.
            Pattern.compile("(?<![\\p{L}\\p{N}_.-])[\\p{L}\\p{N}_-]+(?:\\.[a-z0-9_]+)*"
                    + "\\.[bcdfghjkmnpqstvwxz]{2,}(?![\\p{L}\\p{N}_-]|\\.[\\p{L}\\p{N}_]|://)"),
            Pattern.compile(WORD_START + "v?\\d+(?:\\.\\d+){2,}" + WORD_END),
            Pattern.compile("(?<!\\d)\\d{1,2}\\.\\s?\\d{1,2}\\.\\s?\\d{4}(?!\\d)"),
            Pattern.compile("(?<!\\d)(?:\\+?\\d[\\d ]{7,}\\d)(?!\\d)"),
            Pattern.compile(
                    WORD_START + "[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]{2,}" + WORD_END,
                    Pattern.UNICODE_CASE),
            Pattern.compile(
                    WORD_START + "(?:[A-Za-z][A-Za-z0-9_]*(?:\\+\\+|#)[A-Za-z0-9_]*|"
                            + "[A-Z0-9_]*[a-z][a-z0-9_]*[A-Z][A-Za-z0-9_]*)" + WORD_END)
    };

    private ProtectedText() {}

    static boolean isSafe(String source, String candidate) {
        if (!source.isEmpty() && candidate.isEmpty()) {
            return false;
        }
        if (source.equals(candidate)) {
            return true;
        }
        List<Literal> required = literals(source);
        if (required.isEmpty()) {
            return true;
        }
        Map<String, Integer> available = new HashMap<>();
        for (Literal literal : literals(candidate)) {
            available.merge(literal.value(), 1, Integer::sum);
        }
        for (Literal literal : required) {
            if (available.merge(literal.value(), -1, Integer::sum) < 0) {
                return false;
            }
        }
        return true;
    }

    static BitSet protectedPositions(String text) {
        BitSet positions = new BitSet(text.length());
        for (Literal literal : literals(text)) {
            positions.set(literal.start(), literal.end());
        }
        return positions;
    }

    private static List<Literal> literals(String text) {
        List<Literal> matches = new ArrayList<>();
        Matcher scheme = URL_SCHEME.matcher(text);
        int end = 0;
        while (scheme.find(end)) {
            int start = scheme.start();
            end = urlEnd(text, scheme.end());
            if (end > scheme.end()) {
                String value = stripTrailingPunctuation(text.substring(start, end));
                if (start > 0 && text.charAt(start - 1) == '\'' && value.endsWith("'")) {
                    value = stripTrailingPunctuation(value.substring(0, value.length() - 1));
                }
                matches.add(new Literal(start, start + value.length(), value));
            }
        }
        for (Pattern pattern : PATTERNS) {
            Matcher matcher = pattern.matcher(text);
            while (matcher.find()) {
                String value = stripTrailingPunctuation(matcher.group());
                if (!value.isEmpty()) {
                    matches.add(new Literal(matcher.start(), matcher.start() + value.length(), value));
                }
            }
        }
        matches.sort(Comparator.comparingInt(Literal::start)
                .thenComparing(Comparator.comparingInt(Literal::end).reversed()));

        List<Literal> result = new ArrayList<>();
        int previousEnd = 0;
        for (Literal literal : matches) {
            if (literal.start() < previousEnd) {
                continue;
            }
            result.add(literal);
            previousEnd = literal.end();
        }
        return result;
    }

    private static String stripTrailingPunctuation(String value) {
        int end = value.length();
        while (end > 0 && TRAILING_PUNCTUATION.indexOf(value.charAt(end - 1)) >= 0) {
            end--;
        }
        return value.substring(0, end);
    }

    private static int urlEnd(String text, int end) {
        // Keep paired brackets in IPv6 addresses, paths and queries. An outer closer ends the URL.
        ArrayDeque<Character> closing = new ArrayDeque<>();
        while (end < text.length()) {
            char value = text.charAt(end);
            if (Character.isWhitespace(value) || Character.isSpaceChar(value)
                    || URL_DELIMITERS.indexOf(value) >= 0) {
                break;
            }
            if (value == '(' || value == '[') {
                closing.push(value == '(' ? ')' : ']');
            } else if ((value == ')' || value == ']')
                    && (closing.isEmpty() || closing.pop() != value)) {
                break;
            }
            end++;
        }
        return end;
    }

    private static final class Literal {
        private final int start;
        private final int end;
        private final String value;

        private Literal(int start, int end, String value) {
            this.start = start;
            this.end = end;
            this.value = value;
        }

        private int start() {
            return start;
        }

        private int end() {
            return end;
        }

        private String value() {
            return value;
        }
    }
}
