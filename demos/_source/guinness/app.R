#
# This is a Shiny web application. You can run the application by clicking
# the 'Run App' button above.
#
# Find out more about building applications with Shiny here:
#
#    http://shiny.rstudio.com/
#
options(scipen=999)

confInt <- function(x, popMean){
    
    lb = t.test(x)$conf.int[1]
    ub = t.test(x)$conf.int[2]
    
    return(result = lb <= popMean & popMean <= ub)
}

stdev = mean(c(sqrt(2)*(0.5/qnorm(0.1, lower.tail=FALSE)),
               sqrt(5)*(0.5/qnorm(0.025, lower.tail=FALSE))))
nSims = 100000

library(shiny)
library(ggplot2)
library(shinythemes)
library(dplyr)
library(markdown)


# Define UI for application that draws a histogram
ui <- fluidPage(

    theme = shinytheme("paper"),
    
    # Application title
    titlePanel("Statistics at Guinness"),
    #br(),
    tabsetPanel(
        
        tabPanel("Gosset's Dilemma", br(),
                 column(6, style='border-right: 1px solid black',
                        withMathJax(includeMarkdown("population_text.Rmd")),
                        plotOutput("popDist")),
                 column(6, #style='margin-bottom:30px;border:1px solid; padding: 10px;',
                        withMathJax(includeMarkdown("sample_text.Rmd")),
                        tabsetPanel(
                            tabPanel("n = 2", br(), 
                                fluidRow(
                                    sidebarPanel(width = 4, 
                                                 actionButton("sample2", paste("Collect samples"))),
                                    htmlOutput("sample2Text")
                                ),
                                fluidRow(align="center",
                                    tableOutput('sample2Table'),
                                    
                                ),
                                fluidRow()
                        ),
                        tabPanel("n = 3", br(), 
                                 fluidRow(
                                     sidebarPanel(width = 4, 
                                                  actionButton("sample3", paste("Collect samples"))),
                                     htmlOutput("sample3Text")
                                 ),
                                 fluidRow(align="center",
                                     tableOutput('sample3Table')
                                 ),
                                 fluidRow()
                        ),
                        tabPanel("n = 5", br(), 
                                 fluidRow(
                                     sidebarPanel(width = 4, 
                                                  actionButton("sample5", paste("Collect samples"))),
                                     htmlOutput("sample5Text")
                                 ),
                                 fluidRow(align="center",
                                     tableOutput('sample5Table')
                                 ),
                                 fluidRow()
                        )
                 )
        )
    )
    )
   
)

# Define server logic required to draw a histogram
server <- function(input, output, session) {

    output$popDist <- renderPlot({
        annotationMean <- data.frame(
            x = c(134),
            y = c(0.75),
            label = c(paste("\U003BC =", as.character(133))))
        annotationSigma <- data.frame(
            x = c(134),
            y = c(0.7),
            label = c(paste("\u03C3 =", as.character(round(stdev, 2)))))

        ggplot(data = data.frame(x = c(131, 135)), aes(x)) + 
            stat_function(fun = dnorm, n = 101, args = list(mean = 133, sd = stdev), size=1.5) +
            geom_vline(aes(xintercept=133),
               color="blue", linetype="dashed", size=1.5) + 
            ggtitle("Population Distribution of Degrees Saccharine") +
            ylab("Frequency") + xlab("Degrees Saccharine") + theme_bw() + 
            theme(axis.text.x = element_text(size=11, color="black"),
            axis.text.y = element_text(color="black", size=11),
            plot.title = element_text(color="black", size=14, face="bold.italic"),
            axis.title.x = element_text(color="black", size=12, face="bold"),
            axis.title.y = element_text(color="black", size=12, face="bold")) + 
            geom_text(data=annotationMean, aes(x=x, y=y, label=label), color="black", size=5) + 
            geom_text(data=annotationSigma, aes(x=x, y=y, label=label), color="black", size=5)
    })
    
    sample2 <- eventReactive(input$sample2, {
        n = 2
        samples = matrix(rnorm(n*nSims, 133, stdev), n)
        
        sampleMeans = colMeans(samples)
        p = sum(sampleMeans >= (133-0.5) & sampleMeans <= (133+0.5)) / nSims
        
        
        samp1 = c(samples[,1], mean(samples[,1]), abs(133-mean(samples[,1])))
        samp2 = c(samples[,2], mean(samples[,2]), abs(133-mean(samples[,2])))
        sampPen = c(samples[,nSims-1], mean(samples[,nSims-1]), abs(133-mean(samples[,nSims-1])))
        sampLast = c(samples[,nSims], mean(samples[,nSims]), abs(133-mean(samples[,nSims])))
        
        sample2TableDF = data.frame(rbind(round(samp1,2), 
                                        round(samp2,2), 
                                        c("...", "...", "...", "..."),
                                        round(sampPen, 2),
                                        round(sampLast,2)))
        names(sample2TableDF) = c("Observation #1", "Observation #2", "Mean", "Error")
        rownames(sample2TableDF) = c("Sample 1", "Sample 2" ,"...", 
                                     paste("Sample", as.character(nSims-1)),
                                     paste("Sample", as.character(nSims)))
        
        #sampleMeans = colMeans(matrix(samples, n))
        results = list(sample2TableDF, p)
        
        return(results)
    })
    
    output$sample2Table <- renderTable({
        return(sample2()[[1]])
        
    },rownames = TRUE)
    
    output$sample2Text <- renderText({
        return(paste0("<b>",as.character(round(sample2()[[2]]*100,2)), "%</b> of the sample means are within 0.5 of the known population mean of 133."))
    })
    
    sample3 <- eventReactive(input$sample3, {
        n = 3
        samples = matrix(rnorm(n*nSims, 133, stdev), n)
        sampleMeans = colMeans(samples)
        p = sum(sampleMeans >= (133-0.5) & sampleMeans <= (133+0.5)) / nSims
        
        samp1 = c(samples[,1], mean(samples[,1]), abs(133-mean(samples[,1])))
        samp2 = c(samples[,2], mean(samples[,2]), abs(133-mean(samples[,2])))
        sampPen = c(samples[,nSims-1], mean(samples[,nSims-1]), abs(133-mean(samples[,nSims-1])))
        sampLast = c(samples[,nSims], mean(samples[,nSims]), abs(133-mean(samples[,nSims])))
        
        sample3TableDF = data.frame(rbind(round(samp1,2), 
                                          round(samp2,2), 
                                          c("...", "...", "...", "...", "..."),
                                          round(sampPen, 2),
                                          round(sampLast,2)))
        names(sample3TableDF) = c("Observation #1", "Observation #2", "Observation #3","Mean", "Error")
        rownames(sample3TableDF) = c("Sample 1", "Sample 2" ,"...", 
                                     paste("Sample", as.character(nSims-1)),
                                     paste("Sample", as.character(nSims)))
        
        #sampleMeans = colMeans(matrix(samples, n))
        results = list(sample3TableDF, p)
        
        return(results)
    })
    
    output$sample3Table <- renderTable({
        return(sample3()[[1]])
        
    },rownames = TRUE)
    
    output$sample3Text <- renderText({
        return(paste0("<b>",as.character(round(sample3()[[2]]*100,2)), "%</b> of the sample means are within 0.5 of the known population mean of 133."))
    })
    
    sample5 <- eventReactive(input$sample5, {
        n = 5
        samples = matrix(rnorm(n*nSims, 133, stdev), n)
        sampleMeans = colMeans(samples)
        p = sum(sampleMeans >= (133-0.5) & sampleMeans <= (133+0.5)) / nSims
        
        samp1 = c(samples[,1], mean(samples[,1]), abs(133-mean(samples[,1])))
        samp2 = c(samples[,2], mean(samples[,2]), abs(133-mean(samples[,2])))
        sampPen = c(samples[,nSims-1], mean(samples[,nSims-1]), abs(133-mean(samples[,nSims-1])))
        sampLast = c(samples[,nSims], mean(samples[,nSims]), abs(133-mean(samples[,nSims])))
        
        sample5TableDF = data.frame(rbind(round(samp1,2), 
                                          round(samp2,2), 
                                          c("...", "...", "...", "...", "..."),
                                          round(sampPen, 2),
                                          round(sampLast,2)))
        names(sample5TableDF) = c("Obs #1", "Obs #2", "Obs #3",
                                  "Obs #4", "Obs #5", "Mean", "Error")
        rownames(sample5TableDF) = c("Sample 1", "Sample 2" ,"...", 
                                     paste("Sample", as.character(nSims-1)),
                                     paste("Sample", as.character(nSims)))
        
        #sampleMeans = colMeans(matrix(samples, n))
        results = list(sample5TableDF, p)
        
        return(results)
    })
    
    output$sample5Table <- renderTable({
        return(sample5()[[1]])
        
    },rownames = TRUE)
    
    output$sample5Text <- renderText({
        return(paste0("<b>",as.character(round(sample5()[[2]]*100,2)), "%</b> of the sample means are within 0.5 of the known population mean of 133."))
    })
    
}

# Run the application 
shinyApp(ui = ui, server = server)
