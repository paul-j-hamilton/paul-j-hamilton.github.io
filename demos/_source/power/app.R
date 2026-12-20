#
# This is a Shiny web application. You can run the application by clicking
# the 'Run App' button above.
#
# Find out more about building applications with Shiny here:
#
#    http://shiny.rstudio.com/
#

library(shiny)
library(pwr)
library(ggplot2)
library(knitr)
library(markdown)

pControl = 0.5

# Load and render text
rmdfiles <- "power_text.Rmd"
sapply(rmdfiles, knit, quiet = T)

# Define UI for application that draws a histogram
ui <- fluidPage(

    # Application title
    titlePanel("Power Calculation"),

    # Sidebar with a slider input for number of bins 
    sidebarLayout(
        sidebarPanel(
            sliderInput("p",
                        "Click Rate (Treatment):",
                        min = 0.1,
                        max = 0.9,
                        value = 0.5),
            sliderInput("n",
                        "Sample Size (in Each Experimental Group):",
                        min = 5,
                        max = 1000,
                        value = 30)
            
        ),

        # Show a plot of the generated distribution
        mainPanel(
            withMathJax(includeMarkdown("power_text.Rmd")),
            uiOutput("sampleSize"),
            plotOutput("distPlot")
        )
    )
)

# Define server logic required to draw a histogram
server <- function(input, output) {
    
    output$sampleSize <- renderUI({
        pTreatment = input$p
        pTreatmentSD = sqrt(pTreatment*(1-pTreatment))#
        pControlSD = sqrt(pControl*(1-pControl))#
        
        s <- sqrt((pTreatmentSD^2 + pControlSD^2) / 2)
        diffS <- (pTreatment - pControl) / s
        
        results =  pwr.t.test(d = diffS, n = input$n, sig.level = 0.05)
        power = results$power
        
        withMathJax(
            helpText(paste("$$Power = 1 - \\beta = ", round(power, 2)*100, "\\%$$", sep=""))
        )
    })
    
    output$distPlot <- renderPlot({
        pTreatment = input$p
        pTreatmentSD = sqrt(pTreatment*(1-pTreatment) / input$n*2)#
        pControlSD = sqrt(pControl*(1-pControl) / input$n*2)#
        
        s <- sqrt((pTreatmentSD^2 + pControlSD^2) / 2)
        diffS <- (pTreatment - pControl) / s

        results =  pwr.t.test(d = diffS, n = input$n, sig.level = 0.05)
        #n = results$n
        crit = qt(0.975, input$n*2)
        startHigh = crit*sqrt(pControl*(1-pControl) / input$n*2) + pControl
        endHigh = 1
        startLow = 0
        endLow = 1 - startHigh
        # if (pTreatment < pControl) {
        #     end = 1-start
        #     start = 0
        #     endFlipped = 1
        #     startFlipped = end
        #     }
        
        ggplot(data.frame(x = c(0, 1)), aes(x)) + theme_bw() +
            theme(axis.text.x = element_text(face="bold", size=14),
                  axis.text.y = element_blank(),
                  axis.title.x=element_blank(),
                  axis.title.y=element_blank()) +
            stat_function(fun = dnorm, args = list(mean = pTreatment, sd = pTreatmentSD), 
                          xlim = c(startHigh, endHigh), geom = "area", alpha=0.5, fill="red") +
            stat_function(fun = dnorm, args = list(mean = pTreatment, sd = pTreatmentSD), 
                          xlim = c(startLow, endLow), geom = "area", alpha=0.5, fill="red") +
            stat_function(fun = dnorm, args = list(mean = pTreatment, sd = pTreatmentSD), 
                          xlim = c(endLow, startHigh), geom = "area", alpha=0.5, fill="blue") +
            mapply(function(mean, sd, col, lineType) {
                stat_function(fun = dnorm, args = list(mean = mean, sd = sd), size=1.5, aes(linetype=lineType))#color = col, 
                }, 
                # enter means, standard deviations and colors here
                mean = c(pTreatment, pControl), 
                sd = c(pTreatmentSD, pControlSD), 
                col = c('red', 'black'),
                lineType = c("dashed", "solid")
                    ) +
            
            scale_linetype_identity(name = "",
                                 breaks = c("dashed", "solid"),
                                 labels = c("Treatment", "Control"),
                                 guide = "legend") + 
            theme(legend.text=element_text(size=15),legend.key.size =  unit(1, "in"))

    })
}

# Run the application 
shinyApp(ui = ui, server = server)