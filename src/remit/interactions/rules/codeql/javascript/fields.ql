import javascript
import semmle.javascript.frameworks.ClientRequests

from ClientRequest r, DataFlow::Node n, string role
where
  (n = r.getUrl() and role = "url") or
  (n = r.getADataNode() and role = "data-contribution")
select r.getLocation().getFile().getRelativePath(),
       r.getLocation().getStartLine(), r.getLocation().getStartColumn(),
       r.getLocation().getEndLine(), r.getLocation().getEndColumn(), role,
       n.getLocation().getFile().getRelativePath(),
       n.getLocation().getStartLine(), n.getLocation().getStartColumn(),
       n.getLocation().getEndLine(), n.getLocation().getEndColumn()
