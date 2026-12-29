#set page(paper: "us-letter", margin: 1in)
#set text(size: 10pt, hyphenate: false, ligatures: false)
#set par(leading: 4pt, spacing: 5pt)
#let r = json(bytes(sys.inputs.profile))
#let section(label) = block(above: 10pt, below: 4pt, sticky: true, text(size: 11pt, weight: "bold", label))
#let joined(items) = items.filter(x => x != none and x != "").map(str).join(" | ")
#align(center)[
  #text(size: 16pt, weight: "bold", r.name) \
  #text(size: 9pt, r.contact)
]
#if r.summary != "" {
  section("Summary")
  text(r.summary)
}
#if r.skills.len() > 0 {
  section("Skills")
  text(r.skills.join(", "))
}
#if r.experience.len() > 0 {
  section("Work Experience")
  for job in r.experience {
    block(sticky: true, strong(text(joined((job.title, job.company, job.location, job.dates)))))
    for bullet in job.bullets {
      block(inset: (left: 10pt), text("- " + bullet))
    }
  }
}
#if r.education.len() > 0 {
  section("Education")
  for item in r.education {
    block(text(joined((item.credential, item.institution, item.year))))
  }
}
#if r.certifications.len() > 0 {
  section("Certifications")
  text(r.certifications.join(", "))
}
