import javascript
import semmle.javascript.Errors

from JSParseError e
select e.getLocation().getFile().getRelativePath(),
       e.getLocation().getStartLine(), e.getLocation().getStartColumn(),
       e.getLocation().getEndLine(), e.getLocation().getEndColumn(), "parse-error"
