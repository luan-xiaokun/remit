import javascript
import semmle.javascript.frameworks.ClientRequests

from ClientRequest r
select r.getLocation().getFile().getRelativePath(),
       r.getLocation().getStartLine(), r.getLocation().getStartColumn(),
       r.getLocation().getEndLine(), r.getLocation().getEndColumn(), "modeled-http-request"
